English | [日本語](README_ja.md)

# winshm-py

**winshm-py** is a Python-native reader/writer library for Linux shared memory (IPC) compatible with the [WIN-System](https://wwweic.eri.u-tokyo.ac.jp/WIN/Eindex.html) (Urabe & Tsukada, 1992) developed by the Earthquake Research Institute, The University of Tokyo (ERI).

It enables direct reading and writing of WIN-format time-series seismic data to/from shared memory segments without relying on external C binaries or sub-processes.

This README provides a brief usage guide for `winshm-py`.
For a detailed description of the tool, see:

- Otsuka, H., _A Python Implementation of a Shared-Memory I/O Interface for the WIN System_, Technical Research Report, Earthquake Research Institute, University of Tokyo, _submitted_.

## Overview

The WIN system is a multi-channel seismic waveform data processing system that has been widely used as a standard in Japanese seismic observation networks for many years. Traditionally, access to shared memory has been primarily handled by a suite of C-based tools. The `winshm-py` library enables Python applications to read and write WIN data in real time through the WIN system's shared memory.

The primary purpose of this project is to provide **Python-based access to WIN shared memory**. The shared-memory reader and writer are the core functionality of the library. This project does not aim to replace the entire WIN system with Python. Instead, it is intended to improve compatibility with real-time processing using Python and to lower the barrier to using the WIN system for learning and educational purposes.


For experimental purposes, the repository also includes utilities for sending WIN blocks over MQTT, receiving WIN data over UDP, and recording WIN blocks to files. These are not part of the core library, but are provided as **experimental utilities** for testing data transport and storage paths using the core functionality. The MQTT utilities do not aim to be compatible with `raw2mq` / `mq2raw` of the original WIN-System.

## Key Features

- **Standard Python Implementation**: Communicates directly with Linux shared memory (IPC) without existing WIN binary dependencies or wrapper scripts.
- **Bi-directional Shared Memory I/O**: Supports both reading (`win_shm_reader.py` / `pyshmout.py`) and writing (`win_shm_writer.py` / `pyshmin.py`) WIN format data packets.
- **Compatibility with the Original WIN-System**: Supports the shared memory structures and packet format of the original WIN-System.
- **Experimental MQTT Transport**: `win_shm_mqtt_pub.py` / `win_shm_mqtt_sub.py` can transfer WIN blocks between shared-memory segments via an MQTT broker.
- **Experimental UDP Reception**: `win_udp_recv.py` receives WIN UDP packets and writes the received data to shared memory.
- **Experimental File Recording**: `win_shm_recorder.py` can record WIN blocks from shared memory into minute-based WIN files.

## Repository Structure

### Core shared-memory functionality

- `win_shm_reader.py` / `pyshmout.py`: Shared memory reader components for streaming WIN packets from IPC segments.
- `win_shm_writer.py` / `pyshmin.py`: Shared memory writer components for injecting WIN packets into IPC segments.
- `win_shm_common.py`: Shared memory structure definitions and common IPC utilities.
- `win_packet.py`: WIN packet structures, encoding, and decoding functions.

### Experimental utilities

- `win_shm_mqtt_pub.py`: Reads raw WIN blocks from shared memory and publishes them to an MQTT topic.
- `win_shm_mqtt_sub.py`: Subscribes to an MQTT topic and writes received WIN blocks to shared memory.
- `win_udp_recv.py`: Receives WIN UDP packets and writes the received data to shared memory.
- `win_shm_recorder.py`: Reads WIN blocks from shared memory and records them as minute-based WIN files.
- `win_file.py`: WIN file writing utilities used by the recorder.
- `win_shm_obspy.py`: A sample program that reads WIN blocks from shared memory, feeds them into an ObsPy Stream, and processes the waveform data.

The MQTT, UDP reception, and file-recording utilities are separated from the core shared-memory implementation. They are intended primarily for experiments, testing, and demonstrating example data paths.

## Requirements

- **OS**: Linux / Ubuntu (System V shared memory IPC required)
- **Python**: 3.10+ (tested on Python 3.12)
- **NumPy**: Required for waveform data processing.
- **MQTT utilities**: `paho-mqtt` is required when using the MQTT functionality.
- **MQTT broker**: An MQTT broker such as Mosquitto is required for MQTT experiments.

## Basic Usage

### Reading from Shared Memory

```python
from win_shm_reader import WinShmReader

# Attach to WIN shared memory segment
with WinShmReader(key=11) as reader:
    for block in reader.iter_blocks():
        print(block)
```

### Writing to Shared Memory

```python
from win_shm_writer import WinShmWriter, ShmConfig

# Attach and write a WIN block to shared memory
config = ShmConfig(key=11)

with WinShmWriter(config) as writer:
    writer.write_block(raw_block_bytes)
```

### Using with ObsPy

`winshm-py` can feed WIN waveform data directly into [ObsPy](https://www.obspy.org/). Each decoded WIN block contains a timestamp and one or more channels. These can be converted into ObsPy `Trace` objects and collected in a `Stream` for further processing.

Install ObsPy if it is not already available:

```bash
pip install obspy
```

#### Example: Read WIN data into an ObsPy Stream

```python
from obspy import Stream, Trace, UTCDateTime
from win_shm_reader import WinShmReader

SHM_KEY = 15
CHANNELS = {0x0101, 0x0102}  # WIN channel IDs to read

with WinShmReader(
    key=SHM_KEY,
    target_channels=CHANNELS,
) as reader:

    for block in reader.iter_blocks():
        stream = Stream()

        for channel in block.channels:
            trace = Trace(data=channel.samples.copy())

            trace.stats.starttime = UTCDateTime(block.timestamp)
            trace.stats.sampling_rate = channel.sample_rate

            # Preserve the original WIN channel ID.
            trace.stats.win_channel_id = channel.channel_id

            stream.append(trace)

        print(stream)

        # Apply ObsPy processing here, for example:
        # stream.detrend("demean")
        # stream.filter("bandpass", freqmin=1.0, freqmax=10.0)
```

The example creates an ObsPy `Stream` for each incoming WIN block. Each channel is represented by a `Trace`, with its sampling rate and start time taken from the WIN data. The original WIN channel ID is preserved in `trace.stats.win_channel_id`.

The resulting `Stream` can be used with ObsPy's waveform-processing functions, including filtering, resampling, plotting, and further analysis.

**Notes:**

- Replace `SHM_KEY` and `CHANNELS` with the shared-memory key and channel IDs used in your system.
- Ensure that the WIN timestamp is interpreted in the correct time zone when assigning `trace.stats.starttime`. `UTCDateTime` interprets a naive Python `datetime` as UTC.
- This example creates a new `Stream` for each block. For continuous processing, maintain a buffer and append incoming data while accounting for gaps, overlaps, and sampling-rate changes.

### Command-line examples

#### `pyshmin` — WIN text format to shared memory

`pyshmin` reads the **WIN text format** from standard input, converts it into WIN blocks, and writes the blocks to shared memory.

For example, a WIN text format data stream can be piped directly into `pyshmin`:

```bash
cat waveform.txt | python pyshmin.py 15
```

The WIN text format consists of time information followed by sample data for each channel.

```text
26 09 28 12 00 00 2
0101 100 0.123 0.125 0.121 ...
0102 100 0.456 0.452 0.459 ...
```

When creating a new shared memory segment, its size can be specified:

```bash
cat waveform.txt | python pyshmin.py 15 --shm-size 10
```

#### `pyshmout` — Read WIN data from shared memory

`pyshmout` reads WIN data from shared memory and provides several command-line output modes.

For example, a specific channels can be selected:

```bash
python pyshmout.py 15 -c 0101,0102,0103
```

The WIN data can also be output as text:

```bash
python pyshmout.py 15 -c 0101 -t
```

The `--plot` option provides a real-time terminal display of up to three channels:

```bash
python pyshmout.py 15 --plot 0101,0102,0103
```

In --plot mode, you can select the aggregation metric used for waveform display: last, mean, rms, or p2p. This can be used to check in real time from the terminal whether waveform data is being properly written to shared memory.

```bash
python pyshmout.py 15 --plot 0101 --plot-metric rms
```


## Experimental Utilities

### MQTT: Shared Memory to Shared Memory

The MQTT utilities provide an experimental path for retrieving WIN blocks from shared memory and transferring them to another shared-memory segment via MQTT.

```
[WIN data source]
      |
      v
System-V shared memory
      |
      v
win_shm_mqtt_pub.py
      |
      | MQTT
      v
MQTT broker
      |
      v
win_shm_mqtt_sub.py
      |
      v
System-V shared memory
      |
      v
[WIN data consumer]
```

Publisher example:

```bash
python win_shm_mqtt_pub.py \
    --shm-key 15 \
    --broker 192.168.1.100 \
    --port 1883 \
    --topic win/15/raw
```

Subscriber example:

```bash
python win_shm_mqtt_sub.py \
    --shm-key 16 \
    --shm-size 20 \
    --broker 192.168.1.100 \
    --port 1883 \
    --topic win/15/raw
```

The publisher sends raw WIN blocks as MQTT payloads, and the subscriber writes the received payloads directly into the destination WIN shared-memory segment.

### UDP Reception

`win_udp_recv.py` is an experimental utility that receives WIN UDP packets and writes the received data to System V shared memory.

The receiver monitors UDP packet sequence numbers and logs possible packet loss, duplicate packets, and out-of-order packets.

The receiver currently supports the new WIN UDP packet format (`0xA0`). It can process multiple data blocks contained in a single UDP datagram.

The script operates in receive-only mode and does not send any UDP packets, including acknowledgements or retransmission requests.

Example:

```bash
python win_udp_recv.py \
    --port 12345 \
    --shm-key 15 \
    --shm-size 100
```

The `--shm-size` option specifies the shared-memory size in decimal kilobytes (1 KB = 1,000 bytes). Use `--dry-run` to test packet reception without writing to shared memory.

Basic operation has been verified using the WIN-System's `sendt_raw` command as a UDP data source. The received data was successfully written to shared memory and confirmed using `winshm_view`.

### File Recording

`win_shm_recorder.py` is a simple experimental recorder for writing WIN blocks from shared memory to minute-based WIN files.

```bash
python win_shm_recorder.py \
    --shm-key 15 \
    --output-dir ./win-data
```

By default, the recorder monitors shared memory at a short polling interval. If the reader falls behind and the unread data exceeds the configured threshold, it skips ahead to the position of the latest data block. Use `--no-drop-if-behind` to disable this behavior.

These utilities are intended for experiments and testing of communication and storage paths centered around WIN shared memory. They do not replace the core shared-memory reader/writer functionality.

## License

This project is licensed under the **GNU General Public License v2.0 (GPL-2.0)** - matching the stock WIN-System license by ERI, The University of Tokyo.

## References

- ERI WIN-System HP: [https://wwweic.eri.u-tokyo.ac.jp/WIN/Jindex.html](https://wwweic.eri.u-tokyo.ac.jp/WIN/Jindex.html)
- ERI WIN-System Manual: [https://wwweic.eri.u-tokyo.ac.jp/WIN/man.en/](https://wwweic.eri.u-tokyo.ac.jp/WIN/man.en/)
- Urabe, T., & Tsukada, S., 1992. win --- A Workstation Program for Processing Waveform Data from Microearthquake Networks, Seismological Society of Japan Fall Meeting Abstracts, P-41.
- Urabe, T., 1994. A Common Format for Multi-Channel Earthquake Waveform Data, Seismological Society of Japan Abstracts, No. 2, P-24.
