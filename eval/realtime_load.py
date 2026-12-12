"""Run a real 100-client WebSocket load check against an active classroom."""

import argparse
import asyncio
import json
import time

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException


async def run_load(
    api_origin: str,
    websocket_url: str,
    join_code: str,
    clients: int,
    duration_seconds: int,
) -> dict[str, int | float]:
    """Join distinct students and report measured live delivery completeness."""
    connected = 0
    received: list[set[int]] = [set() for _ in range(clients)]
    errors = 0

    async def participant(index: int) -> None:
        nonlocal connected, errors
        try:
            async with httpx.AsyncClient(base_url=api_origin, timeout=10) as client:
                joined = await client.post(
                    "/api/v1/participants/join",
                    json={"join_code": join_code, "display_name": f"Load {index}"},
                )
                joined.raise_for_status()
                body = joined.json()
                ticket_response = await client.post(
                    "/api/v1/realtime/ticket",
                    json={"classroom_id": body["classroom"]["classroom_id"]},
                    headers={
                        "Origin": api_origin.rsplit(":", 1)[0] + ":3000",
                        "X-Participant-Token": body["participant_token"],
                    },
                )
                ticket_response.raise_for_status()
                socket_url = (
                    f"{websocket_url}?ticket={ticket_response.json()['ticket']}"
                )
                async with connect(
                    socket_url,
                    origin=api_origin.rsplit(":", 1)[0] + ":3000",
                    max_size=4096,
                    open_timeout=10,
                ) as websocket:
                    await websocket.send(
                        json.dumps({"type": "resume", "last_seen_seq": None})
                    )
                    connected += 1
                    deadline = time.monotonic() + duration_seconds
                    while time.monotonic() < deadline:
                        try:
                            raw = await asyncio.wait_for(websocket.recv(), timeout=2)
                        except TimeoutError:
                            await websocket.send(json.dumps({"type": "heartbeat"}))
                            continue
                        message = json.loads(raw)
                        if message.get("type") == "caption.final":
                            received[index].add(message["seq"])
        except (
            httpx.HTTPError,
            WebSocketException,
            OSError,
            TimeoutError,
            ValueError,
            KeyError,
        ):
            errors += 1

    started_at = time.monotonic()
    await asyncio.gather(*(participant(index) for index in range(clients)))
    elapsed = time.monotonic() - started_at
    all_sequences = set().union(*received)
    missing = sum(len(all_sequences - sequences) for sequences in received)
    return {
        "target_clients": clients,
        "connected_clients": connected,
        "connection_errors": errors,
        "distinct_finals_seen": len(all_sequences),
        "client_caption_gaps": missing,
        "elapsed_seconds": round(elapsed, 2),
        "mean_finals_per_client": round(sum(map(len, received)) / max(connected, 1), 2),
    }


def main() -> None:
    """Parse CLI settings and print a machine-readable result."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-origin", default="http://localhost:8000")
    parser.add_argument(
        "--websocket-url",
        default="ws://localhost:8000/api/v1/realtime/ws",
    )
    parser.add_argument("--join-code", required=True)
    parser.add_argument("--clients", type=int, default=100)
    parser.add_argument("--duration-seconds", type=int, default=30)
    args = parser.parse_args()
    result = asyncio.run(
        run_load(
            args.api_origin,
            args.websocket_url,
            args.join_code,
            args.clients,
            args.duration_seconds,
        )
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
