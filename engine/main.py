"""MemeCam Python processing engine entry point (standalone & Tauri sidecar)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import secrets
import signal
import sys

from engine.config import DEFAULT_IPC_HOST, DEFAULT_IPC_PORT, DEFAULT_PREVIEW_PORT
from engine.ipc.preview_server import PreviewServer
from engine.ipc.server import IPCServer
from engine.pipeline import MemeCamPipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("memecam.main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MemeCam Local Processing Engine")
    parser.add_argument("--host", default=DEFAULT_IPC_HOST, help="Loopback bind host (127.0.0.1)")
    parser.add_argument("--ipc-port", type=int, default=DEFAULT_IPC_PORT, help="WebSocket IPC port")
    parser.add_argument(
        "--preview-port", type=int, default=DEFAULT_PREVIEW_PORT, help="HTTP preview server port"
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("MEMECAM_IPC_TOKEN", ""),
        help="Shared bearer token for local IPC authentication",
    )
    parser.add_argument(
        "--diagnostic",
        action="store_true",
        help="Start in diagnostic color-bars mode",
    )
    parser.add_argument(
        "--no-hotkeys",
        action="store_true",
        help="Disable global keyboard shortcut listener",
    )
    return parser.parse_args(argv)


async def run_engine(args: argparse.Namespace) -> None:
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Security policy: MemeCam engine must bind strictly to loopback (127.0.0.1).")

    token = args.token or secrets.token_urlsafe(24)
    shutdown_event = asyncio.Event()

    ipc_server_holder: list[IPCServer] = []

    def _event_sink(event_type: str, payload: dict) -> None:
        if ipc_server_holder:
            ipc_server_holder[0].broadcast_from_thread(event_type, payload)

    pipeline = MemeCamPipeline(
        event_sink=_event_sink,
        enable_hotkeys=not args.no_hotkeys,
    )
    if args.diagnostic:
        pipeline.set_diagnostic_mode(True)

    def _resolve_meme_path(meme_id: str) -> str | None:
        meme = pipeline.db.get_meme(meme_id)
        return meme["file_path"] if meme else None

    preview_server = PreviewServer(
        host=args.host,
        port=args.preview_port,
        token=token,
        preview_store=pipeline.preview_store,
        resolve_meme_path=_resolve_meme_path,
    )
    actual_preview_port = preview_server.start()

    ipc_server = IPCServer(
        pipeline=pipeline,
        host=args.host,
        port=args.ipc_port,
        token=token,
        preview_port=actual_preview_port,
        on_shutdown_requested=shutdown_event,
    )
    ipc_server_holder.append(ipc_server)

    pipeline.start()
    actual_ipc_port = await ipc_server.start()

    # Emit machine-readable startup banner for Tauri sidecar / dev launcher
    banner = {
        "event": "MEMECAM_ENGINE_STARTED",
        "ws_url": f"ws://{args.host}:{actual_ipc_port}",
        "preview_url": f"http://{args.host}:{actual_preview_port}",
        "ipc_port": actual_ipc_port,
        "preview_port": actual_preview_port,
        "token_set": True,
    }
    print(json.dumps(banner), flush=True)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown_event.set)
        except NotImplementedError:
            # Windows ProactorEventLoop does not support add_signal_handler
            signal.signal(sig, lambda *_a: loop.call_soon_threadsafe(shutdown_event.set))

    await shutdown_event.wait()
    logger.info("Shutting down MemeCam engine cleanly...")
    await ipc_server.stop()
    preview_server.stop()
    pipeline.stop()
    logger.info("MemeCam engine stopped.")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        asyncio.run(run_engine(args))
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception:
        logger.exception("Fatal engine error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
