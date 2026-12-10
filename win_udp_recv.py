#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Receive standard WIN UDP packets and write their second blocks to WIN SHM.

This is an experimental, passive receiver. It never sends UDP datagrams and
therefore does not issue retransmission requests or acknowledgements.
"""

from __future__ import annotations

import argparse
import logging
import socket
import struct
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from win_packet import decode_bcd_time, get_channel_block_size
from win_shm_writer import ShmConfig, WinShmWriter

LOG = logging.getLogger("win_udp_recv")
WIN_UDP_ID = 0xA0
UDP_HEADER_SIZE = 3
MAX_UDP_PAYLOAD = 65507


@dataclass(frozen=True)
class WinUdpPacket:
    packet_number: int
    original_number: int
    identification: int
    # Each item is (timestamp, channel-data bytes). Channel data is preserved
    # byte-for-byte; no decompression/re-encoding is performed.
    blocks: Tuple[Tuple[datetime, bytes], ...]


def _parse_channel_data(data: bytes, packet_number: int) -> None:
    """Validate that data consists of one or more complete WIN channel blocks."""
    pos = 0
    count = 0
    view = memoryview(data)

    while pos < len(view):
        remaining = view[pos:]
        if len(remaining) < 8:
            raise ValueError(
                f"packet {packet_number}: truncated channel block at offset {pos}"
            )
        channel_size = get_channel_block_size(remaining)
        if channel_size <= 0:
            raise ValueError(
                f"packet {packet_number}: invalid channel header at offset {pos}"
            )
        if channel_size > len(remaining):
            raise ValueError(
                f"packet {packet_number}: channel block overruns second block "
                f"at offset {pos} (need {channel_size}, have {len(remaining)})"
            )
        pos += channel_size
        count += 1

    if count == 0:
        raise ValueError(f"packet {packet_number}: second block has no channels")


def parse_win_udp_packet(payload: bytes) -> WinUdpPacket:
    """Parse one WIN UDP datagram in the standard 0xA0 packet format.

    Datagram layout:
      packet number (1), original packet number (1), identifier 0xA0 (1),
      followed by one or more [block size (2), BCD time (6), channel data].

    The 2-byte block size counts itself and all following bytes in that
    second-block record.
    """
    if len(payload) < UDP_HEADER_SIZE:
        raise ValueError(f"datagram too short for WIN UDP header: {len(payload)} bytes")

    packet_number, original_number, identification = payload[:3]
    if identification != WIN_UDP_ID:
        raise ValueError(
            f"unsupported WIN UDP identifier 0x{identification:02X}; "
            f"expected 0x{WIN_UDP_ID:02X}"
        )

    pos = UDP_HEADER_SIZE
    blocks: List[Tuple[datetime, bytes]] = []
    view = memoryview(payload)

    while pos < len(view):
        if len(view) - pos < 2:
            raise ValueError(f"packet {packet_number}: truncated second-block size")

        block_size = struct.unpack_from(">H", view, pos)[0]
        # The size includes its own 2-byte field, 6-byte timestamp and data.
        if block_size < 10:
            raise ValueError(
                f"packet {packet_number}: invalid second-block size {block_size}"
            )
        end = pos + block_size
        if end > len(view):
            raise ValueError(
                f"packet {packet_number}: second block overruns datagram "
                f"(end={end}, datagram={len(view)})"
            )

        timestamp_bytes = view[pos + 2:pos + 8]
        timestamp = decode_bcd_time(timestamp_bytes)
        if timestamp is None:
            raise ValueError(
                f"packet {packet_number}: invalid BCD timestamp "
                f"{bytes(timestamp_bytes).hex()}"
            )

        channel_data = bytes(view[pos + 8:end])
        _parse_channel_data(channel_data, packet_number)
        blocks.append((timestamp, channel_data))
        pos = end

    if not blocks:
        raise ValueError(f"packet {packet_number}: datagram contains no second blocks")

    return WinUdpPacket(
        packet_number=packet_number,
        original_number=original_number,
        identification=identification,
        blocks=tuple(blocks),
    )


def make_shm_block(timestamp: datetime, channel_data: bytes, write_time: Optional[int] = None) -> bytes:
    """Build the default recvt-style shared-memory block (without EOB trailer)."""
    if write_time is None:
        write_time = int(time.time())
    if not 0 <= write_time <= 0xFFFFFFFF:
        raise ValueError("write_time must fit in an unsigned 32-bit integer")

    # Shared-memory block size includes its own 4-byte size field.
    block_size = 4 + 4 + 6 + len(channel_data)
    if block_size > 0xFFFFFFFF:
        raise ValueError("shared-memory block is too large")

    return (
        struct.pack(">I", block_size)
        + struct.pack(">I", write_time)
        + bytes.fromhex(timestamp.strftime("%y%m%d%H%M%S"))
        + channel_data
    )


class SequenceMonitor:
    """Log packet-number gaps per UDP sender; never requests retransmission."""

    def __init__(self) -> None:
        self.last_number: Dict[Tuple[str, int], int] = {}

    def observe(self, source: Tuple[str, int], number: int) -> str:
        previous = self.last_number.get(source)
        if previous is None:
            self.last_number[source] = number
            return "first"

        delta = (number - previous) & 0xFF
        if delta == 0:
            return "duplicate"
        if delta == 1:
            self.last_number[source] = number
            return "ok"
        if delta < 128:
            self.last_number[source] = number
            LOG.warning(
                "possible packet loss from %s:%d: previous=%d current=%d missing=%d",
                source[0], source[1], previous, number, delta - 1,
            )
            return "gap"

        # Do not move the sequence reference backwards. A delayed packet may
        # arrive after a later packet and should not create a false gap next.
        LOG.info(
            "out-of-order packet from %s:%d: previous=%d current=%d",
            source[0], source[1], previous, number,
        )
        return "out-of-order"


def receive_loop(args: argparse.Namespace) -> int:
    writer: Optional[WinShmWriter] = None
    if not args.dry_run:
        if args.shm_key is None:
            raise ValueError("--shm-key is required unless --dry-run is specified")
        config = ShmConfig(
            key=args.shm_key,
            create_size=args.shm_size * 1000,
            # Incoming blocks are written as supplied by this adapter.
            # The default recvt shared-memory format has no trailing EOB size.
            add_eob_size=False,
        )
        writer = WinShmWriter(config)

    monitor = SequenceMonitor()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, args.rcvbuf_kb * 1024)
        sock.bind((args.bind, args.port))
        LOG.info(
            "Listening on %s:%d (passive receive only; no UDP packets will be sent)%s",
            args.bind, args.port, " [dry-run]" if args.dry_run else "",
        )

        while True:
            payload, source = sock.recvfrom(MAX_UDP_PAYLOAD)
            try:
                packet = parse_win_udp_packet(payload)
            except ValueError as exc:
                LOG.warning("discarding malformed datagram from %s:%d: %s", *source, exc)
                continue

            sequence_status = monitor.observe(source, packet.packet_number)
            if sequence_status == "duplicate":
                LOG.warning(
                    "duplicate packet number from %s:%d: %d (datagram ignored)",
                    source[0], source[1], packet.packet_number,
                )
                continue

            is_retransmission = packet.packet_number != packet.original_number
            LOG.debug(
                "packet from %s:%d no=%d original=%d blocks=%d bytes=%d%s",
                source[0], source[1], packet.packet_number,
                packet.original_number, len(packet.blocks), len(payload),
                " retransmission" if is_retransmission else "",
            )

            for timestamp, channel_data in packet.blocks:
                if writer is not None:
                    shm_block = make_shm_block(timestamp, channel_data)
                    writer.write_block(shm_block)
                LOG.info(
                    "%s:%d packet=%d time=%s channels-bytes=%d%s",
                    source[0], source[1], packet.packet_number,
                    timestamp.strftime("%Y-%m-%d %H:%M:%S"), len(channel_data),
                    " [dry-run]" if args.dry_run else "",
                )
    finally:
        sock.close()
        if writer is not None:
            writer.close()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Passive WIN UDP receiver -> WIN shared memory (no resend requests)"
    )
    parser.add_argument("--bind", default="0.0.0.0", help="Local address to bind (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, required=True, help="UDP port to receive WIN data")
    parser.add_argument("--shm-key", type=lambda value: int(value, 0), help="Target System V SHM key")
    parser.add_argument(
        "--shm-size", type=int, default=0,
        help="Create SHM segment if absent; size in decimal KB (1000 bytes/KB)",
    )
    parser.add_argument("--rcvbuf-kb", type=int, default=256, help="UDP receive buffer size in KB")
    parser.add_argument("--dry-run", action="store_true", help="Parse and log packets without writing SHM")
    parser.add_argument("--debug", action="store_true", help="Enable packet-level debug logging")
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.shm_size < 0:
        parser.error("--shm-size must be zero or greater")
    if args.rcvbuf_kb <= 0:
        parser.error("--rcvbuf-kb must be greater than zero")

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )

    try:
        receive_loop(args)
    except KeyboardInterrupt:
        LOG.info("Stopped by user")
    except (OSError, RuntimeError, ValueError) as exc:
        LOG.error("receiver stopped: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
