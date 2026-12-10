#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Read WIN shared memory and process a rolling ObsPy Stream.

The script keeps a short rolling waveform window per channel, merges adjacent
WIN blocks, applies an optional bandpass filter to a copy, and reports RMS.

Requires:
    pip install obspy numpy

Run from the directory containing win_shm_reader.py and its companion modules.
Example:
    python win_shm_obspy.py --shm-key 15 --channels 0101,0102 --timezone UTC
    python win_shm_obspy.py --shm-key 15 --channels 0101 --timezone +09:00
"""

from __future__ import annotations

import argparse
import sys
from datetime import timezone, timedelta
from typing import Optional

import numpy as np
from obspy import Stream, Trace, UTCDateTime

from win_shm_reader import WinShmReader


def parse_timezone(value: str):
    """Parse UTC, JST, or a fixed offset such as +09:00 / -05:00."""
    value = value.strip().upper()
    if value in ("UTC", "Z", "+00:00", "-00:00"):
        return timezone.utc
    if value in ("JST", "JAPAN"):
        return timezone(timedelta(hours=9))

    if len(value) == 6 and value[0] in "+-" and value[3] == ":":
        try:
            hours = int(value[1:3])
            minutes = int(value[4:6])
        except ValueError as exc:
            raise argparse.ArgumentTypeError("Invalid timezone offset") from exc
        if hours > 23 or minutes > 59:
            raise argparse.ArgumentTypeError("Invalid timezone offset")
        total = hours * 60 + minutes
        if value[0] == "-":
            total = -total
        return timezone(timedelta(minutes=total))

    raise argparse.ArgumentTypeError(
        "Timezone must be UTC, JST, or an offset such as +09:00"
    )


def parse_channels(value: Optional[str]) -> Optional[set[int]]:
    if not value:
        return None
    result = set()
    for item in value.replace(" ", ",").split(","):
        item = item.strip()
        if not item:
            continue
        if item.lower().startswith("0x"):
            result.add(int(item, 16))
        else:
            # WIN channel IDs are conventionally hexadecimal (e.g. 0101).
            result.add(int(item, 16))
    return result or None


def win_datetime_to_obspy(timestamp, tz) -> UTCDateTime:
    """Interpret the timezone-naive WIN timestamp in the selected timezone."""
    aware = timestamp.replace(tzinfo=tz)
    return UTCDateTime(aware)


def make_trace(channel, timestamp, tz) -> Trace:
    data = np.asarray(channel.samples, dtype=np.float64)
    tr = Trace(data=data.copy())
    tr.stats.starttime = win_datetime_to_obspy(timestamp, tz)
    tr.stats.sampling_rate = float(channel.sample_rate)

    # WIN channel IDs are hexadecimal numeric identifiers, not SEED channel
    # codes. Store them in stats.location for convenient identification.
    tr.stats.network = "XX"
    tr.stats.station = "WIN"
    tr.stats.location = channel.channel_id[-2:].zfill(2)
    tr.stats.channel = "W" + channel.channel_id[-2:].zfill(2)

    # Preserve the full WIN channel ID in custom Trace.stats metadata.
    tr.stats.win_channel_id = channel.channel_id
    return tr


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Feed WIN shared-memory blocks into a rolling ObsPy Stream"
    )
    parser.add_argument("--shm-key", type=lambda x: int(x, 0), required=True)
    parser.add_argument(
        "--channels",
        help="Comma-separated WIN channel IDs in hexadecimal, e.g. 0101,0102",
    )
    parser.add_argument(
        "--timezone",
        type=parse_timezone,
        default=timezone.utc,
        help="Timezone represented by WIN timestamps: UTC, JST, or +09:00 (default: UTC)",
    )
    parser.add_argument(
        "--window",
        type=float,
        default=60.0,
        help="Rolling window length in seconds (default: 60)",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.1,
        help="Shared-memory polling interval in seconds (default: 0.1)",
    )
    parser.add_argument(
        "--bandpass",
        nargs=2,
        type=float,
        metavar=("FREQMIN", "FREQMAX"),
        help="Optional bandpass filter in Hz, e.g. --bandpass 1 10",
    )
    parser.add_argument(
        "--report-every",
        type=float,
        default=1.0,
        help="Minimum seconds between status reports per channel (default: 1)",
    )
    args = parser.parse_args()

    if args.window <= 0:
        parser.error("--window must be > 0")
    if args.report_every <= 0:
        parser.error("--report-every must be > 0")
    if args.bandpass:
        fmin, fmax = args.bandpass
        if fmin <= 0 or fmax <= fmin:
            parser.error("--bandpass requires 0 < FREQMIN < FREQMAX")

    target_channels = parse_channels(args.channels)

    # Keep one rolling ObsPy Trace per WIN channel. The Stream is the live
    # collection of those traces; each update replaces a channel's trace with
    # its merged rolling waveform.
    stream = Stream()
    last_report: dict[str, UTCDateTime] = {}
    last_end: dict[str, UTCDateTime] = {}

    print(
        f"[ObsPy] SHM key={hex(args.shm_key)}, window={args.window:g}s, "
        f"timezone={args.timezone}",
        file=sys.stderr,
    )
    print("[ObsPy] Press Ctrl+C to stop.", file=sys.stderr)

    try:
        with WinShmReader(
            key=args.shm_key,
            sleep=args.sleep,
            target_channels=target_channels,
        ) as reader:
            for block in reader.iter_blocks():
                block_stream = Stream()
                for channel in block.channels:
                    if channel.sample_rate <= 0 or len(channel.samples) == 0:
                        continue
                    block_stream.append(make_trace(channel, block.timestamp, args.timezone))

                if not block_stream:
                    continue

                for incoming in block_stream:
                    channel_id = incoming.stats.win_channel_id
                    existing = next(
                        (
                            tr for tr in stream
                            if tr.stats.win_channel_id == channel_id
                        ),
                        None,
                    )

                    # Detect time gaps/overlaps rather than silently pretending
                    # every incoming block is contiguous.
                    if existing is not None:
                        expected = existing.stats.endtime + (1.0 / existing.stats.sampling_rate)
                        delta = float(incoming.stats.starttime - expected)
                        tolerance = 0.5 / existing.stats.sampling_rate

                        if abs(delta) > tolerance:
                            print(
                                f"[gap/overlap] CH={channel_id} "
                                f"delta={delta:+.6f}s "
                                f"previous_end={existing.stats.endtime} "
                                f"next_start={incoming.stats.starttime}",
                                file=sys.stderr,
                            )
                            # Start a new segment for this channel rather than
                            # merging across an unexplained discontinuity.
                            stream.traces = [
                                tr for tr in stream
                                if tr.stats.win_channel_id != channel_id
                            ]
                            existing = None

                    if existing is None:
                        stream.append(incoming)
                    else:
                        #existing.data = np.concatenate((existing.data, incoming.data))
                        #existing.stats.endtime = incoming.stats.endtime
                        existing.data = np.concatenate((existing.data, incoming.data))
                        
                    # Keep only the most recent window. ObsPy trim updates the
                    # trace's start/end times along with the data.
                    current = next(
                        tr for tr in stream
                        if tr.stats.win_channel_id == channel_id
                    )
                    cutoff = current.stats.endtime - args.window
                    if cutoff > current.stats.starttime:
                        current.trim(
                            starttime=cutoff,
                            endtime=current.stats.endtime,
                            nearest_sample=False,
                            pad=False,
                        )

                    now = current.stats.endtime
                    previous_report = last_report.get(channel_id)
                    if (
                        previous_report is not None
                        and float(now - previous_report) < args.report_every
                    ):
                        continue

                    # Process a copy so filtering does not repeatedly modify
                    # the stored raw rolling trace.
                    work = current.copy()
                    if args.bandpass:
                        fmin, fmax = args.bandpass
                        nyquist = work.stats.sampling_rate / 2.0
                        if fmax >= nyquist:
                            print(
                                f"[skip filter] CH={channel_id}: "
                                f"fmax={fmax:g} Hz must be below Nyquist "
                                f"({nyquist:g} Hz)",
                                file=sys.stderr,
                            )
                            continue
                        work.detrend("demean")
                        work.filter(
                            "bandpass",
                            freqmin=fmin,
                            freqmax=fmax,
                            corners=2,
                            zerophase=True,
                        )

                    rms = float(np.sqrt(np.mean(np.square(work.data, dtype=np.float64))))
                    print(
                        f"{now} CH={channel_id} "
                        f"n={work.stats.npts} "
                        f"fs={work.stats.sampling_rate:g}Hz "
                        f"RMS={rms:.6g} "
                        f"window={work.stats.starttime}..{work.stats.endtime}"
                    )
                    last_report[channel_id] = now

    except KeyboardInterrupt:
        print("\n[ObsPy] Stopped.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
