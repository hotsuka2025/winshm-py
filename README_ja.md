[English](README.md) | 日本語

# winshm-py

**winshm-py** は、東京大学地震研究所（ERI）が開発した [WINシステム](https://wwweic.eri.u-tokyo.ac.jp/WIN/Jindex.html) (卜部・束田 1992)と互換性のある、Linux共有メモリ（IPC）用の Python ネイティブな読み書きライブラリです。

C言語の外部バイナリやサブプロセスを呼び出すことなく、Pythonから直接共有メモリセグメント上の WIN 形式波形データの読み出しおよび書き込みが行えます。

本 README は `winshm-py` の簡単な使用案内です。詳細は下記文献を参照してください。

- 大塚宏徳, _PythonによるWINシステム共有メモリの入出力インターフェイスの実装_, 東京大学地震研究所技術研究報告, _投稿中_．

## 概要

WINシステムは、日本の地震観測網において長年標準的に利用されてきた多チャネル地震波形データ処理システムです。従来、共有メモリへのアクセスはC言語製ツール群が中心でしたが、`winshm-py` は WINシステムの共有メモリを介して、PythonからリアルタイムにWINデータを読み書きできます。

本プロジェクトの主目的は、**PythonからWIN共有メモリへアクセスすること**です。共有メモリの読み書き機能がライブラリの中心的な機能です。WINシステム全体のPythonによる置き換えを目指しているものではありません。Pythonを用いたリアルタイム処理との親和性向上や、学習目的でWINシステムを利用する際のハードルを下げる事を期待しています。

また実験用の補助機能として、WINブロックを MQTT 経由で送受信するツール、UDP経由でWINデータを受信するツール、および共有メモリ上のWINブロックをファイルへ保存するツールを用意しています。これらはライブラリの本体ではなく、コア機能を使ったデータ通信や保存経路を試すための**実験用ユーティリティ**という位置づけです。MQTT通信機能について、本家WINシステムの raw2mq/mq2raw との互換性は考慮していません。

## 主な特徴

- **標準的 Python 実装**: 既存のWINバイナリ依存やラッパースクリプトなしで Linux 共有メモリ (IPC) と直接通信。
- **双方向の共有メモリ I/O**: 共有メモリからの読み込み (`win_shm_reader.py` / `pyshmout.py`) および書き込み (`win_shm_writer.py` / `pyshmin.py`) の両方に対応。
- **本家 WIN との互換性**: WINシステムの共有メモリ構造およびパケット形式に対応。
- **実験用 MQTT 通信**: `win_shm_mqtt_pub.py` / `win_shm_mqtt_sub.py` により、MQTT ブローカーを介して共有メモリ間でWINブロックを転送できます。
- **実験用 UDP 受信**: `win_udp_recv.py` により、WIN UDPパケットを受信して共有メモリへ書き込めます。
- **実験用ファイル保存**: `win_shm_recorder.py` により、共有メモリ上のWINブロックを分単位のWINファイルとして保存できます。

## リポジトリ構成

### 共有メモリのコア機能

- `win_shm_reader.py` / `pyshmout.py`: 共有メモリセグメントから WIN パケットを取得するリーダーコンポーネント。
- `win_shm_writer.py` / `pyshmin.py`: 共有メモリセグメントへ WIN パケットを注入するライターコンポーネント。
- `win_shm_common.py`: 共有メモリ構造体の定義および IPC 共通ユーティリティ。
- `win_packet.py`: WIN パケット構造の解析・パッキング関数。

### 実験用ユーティリティ

- `win_shm_mqtt_pub.py`: 共有メモリからWINブロックを読み出し、MQTTトピックへ送信します。
- `win_shm_mqtt_sub.py`: MQTTトピックを購読し、受信したWINブロックを共有メモリへ書き込みます。
- `win_udp_recv.py`: WIN UDPパケットを受信し、受信データを共有メモリへ書き込みます。
- `win_shm_recorder.py`: 共有メモリからWINブロックを読み出し、分単位のWINファイルとして保存します。
- `win_file.py`: レコーダーが使用するWINファイル書き込みユーティリティ。
- `win_shm_obspy.py`: 共有メモリからWINブロックを読み出し、ObsPyのStreamに取り込んで処理するサンプルプログラム。

MQTT通信、UDP受信、およびファイル保存のユーティリティは、共有メモリのコア実装とは分離しています。主に実験、動作確認、データ経路の例示を目的としています。

## 動作環境

- **OS**: Linux / Ubuntu (System V 共有メモリ IPC 環境が必要)
- **Python**: 3.10 以上 (Python 3.12 でテスト)
- **NumPy**: 波形データ処理に必要。
- **MQTT ユーティリティ**: MQTT機能を使用する場合は `paho-mqtt` が必要。
- **MQTT ブローカー**: MQTT実験には Mosquitto などの MQTT ブローカーが必要。

## 基本的な使い方

### 共有メモリからの読み込み

```python
from win_shm_reader import WinShmReader

# 共有メモリセグメントにアタッチ
with WinShmReader(key=11) as reader:
    for block in reader.iter_blocks():
        print(block)
```

### 共有メモリへの書き込み

```python
from win_shm_writer import WinShmWriter, ShmConfig

# 共有メモリセグメントへWINブロックを書き込み
config = ShmConfig(key=11)

with WinShmWriter(config) as writer:
    writer.write_block(raw_block_bytes)
```

### ObsPy との連携

`winshm-py` では、WIN共有メモリから読み出した波形データを [ObsPy](https://www.obspy.org/) の `Trace` および `Stream` オブジェクトに変換し、波形処理に利用できます。

ObsPy がインストールされていない場合は、次のコマンドでインストールしてください。

```bash
pip install obspy
```

#### 使用例：WINデータをObsPy Streamに読み込む

```python
from obspy import Stream, Trace, UTCDateTime
from win_shm_reader import WinShmReader

SHM_KEY = 15
CHANNELS = {0x0101, 0x0102}  # 読み込むWINチャンネルID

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

            # 元のWINチャンネルIDを保持する
            trace.stats.win_channel_id = channel.channel_id

            stream.append(trace)

        print(stream)

        # ここからObsPyによる波形処理が可能
        # stream.detrend("demean")
        # stream.filter("bandpass", freqmin=1.0, freqmax=10.0)
```

この例では、受信したWINブロックごとにObsPyの `Stream` を作成します。各チャンネルのデータは `Trace` に変換され、WINデータの時刻とサンプリング周波数が設定されます。また、元のWINチャンネルIDは `trace.stats.win_channel_id` に保持されます。

生成した `Stream` は、フィルタ処理、リサンプリング、波形表示など、ObsPyが提供する各種波形処理に利用できます。

**注意事項：**

- `SHM_KEY` と `CHANNELS` は、使用する共有メモリキーとチャンネルIDに合わせて変更してください。
- `trace.stats.starttime` に設定する際は、WINの時刻がどのタイムゾーンで表現されているかに注意してください。`UTCDateTime` は、タイムゾーン情報のないPythonの `datetime` をUTCとして解釈します。
- この例ではWINブロックごとに新しい `Stream` を作成します。連続波形処理を行う場合は、データをバッファリングし、時刻の欠落や重複、サンプリング周波数の変化を考慮する必要があります。

### コマンドラインツールの使用例

#### `pyshmin` — WIN テキストフォーマットから共有メモリへ

`pyshmin` は、標準入力から受け取った **WIN テキストフォーマット**を WIN ブロックに変換し、共有メモリへ書き込みます。

例えば、WIN テキストフォーマットのデータをパイプで渡して使用できます。

```bash
cat waveform.txt | python pyshmin.py 15
```

WIN テキストフォーマットは、時刻情報とチャンネルごとのサンプルデータから構成されます。

```text
26 09 28 12 00 00 2
0101 100 0.123 0.125 0.121 ...
0102 100 0.456 0.452 0.459 ...
```

共有メモリを新規作成する場合は、サイズを指定できます。

```bash
cat waveform.txt | python pyshmin.py 15 --shm-size 10
```

#### `pyshmout` — 共有メモリから WIN データを読み出す

`pyshmout` は、共有メモリに格納された WIN データを読み出して表示するコマンドラインツールです。

例えば、特定のチャンネルだけを表示できます。

```bash
python pyshmout.py 15 -c 0101,0102,0103
```

WIN データをテキスト形式で出力することもできます。

```bash
python pyshmout.py 15 -c 0101 -t
```

また、`--plot` オプションを使用すると、最大3チャンネルの波形をターミナル上にリアルタイム表示できます。

```bash
python pyshmout.py 15 --plot 0101,0102,0103
```

`--plot モードでは、波形表示に使用する集約指標を last、mean、rms、p2p から選択できます。共有メモリへのデータ入力が正常に行われているかを、ターミナル上でリアルタイムに確認する用途に利用できます。

```bash
python pyshmout.py 15 --plot 0101 --plot-metric rms
```


## 実験用ユーティリティ

### MQTT：共有メモリ間のデータ転送

MQTTユーティリティでは、WINブロックを共有メモリから取り出し、MQTTを経由して別の共有メモリへ転送する実験的な経路を構成できます。

```
[WINデータ供給元]
      |
      v
System-V共有メモリ
      |
      v
win_shm_mqtt_pub.py
      |
      | MQTT
      v
MQTTブローカー
      |
      v
win_shm_mqtt_sub.py
      |
      v
System-V共有メモリ
      |
      v
[WINデータ利用側]
```

Publisher の例:

```bash
python win_shm_mqtt_pub.py \
    --shm-key 15 \
    --broker 192.168.1.100 \
    --port 1883 \
    --topic win/15/raw
```

Subscriber の例:

```bash
python win_shm_mqtt_sub.py \
    --shm-key 16 \
    --shm-size 20 \
    --broker 192.168.1.100 \
    --port 1883 \
    --topic win/15/raw
```

Publisher は生のWINブロックをMQTT payloadとして送信し、Subscriber は受信したpayloadを転送先のWIN共有メモリへ直接書き込みます。

### UDP受信

`win_udp_recv.py` は、UDP経由で送信されるWINパケットを受信し、System V 共有メモリへ書き込む実験用ユーティリティです。

UDPパケットのシーケンス番号を監視し、欠落の可能性、重複、および順序入れ替わりをログに記録します。

現在は、新形式のWIN UDPパケット（識別子`0xA0`）に対応しています。1つのUDPデータグラムに複数のデータブロックが含まれる場合も処理できます。

本スクリプトは受信専用であり、ACK（受信確認）や再送要求を含め、UDPパケットを送信元へ返す処理は行いません。

使用例：

```bash
python win_udp_recv.py \
    --port 12345 \
    --shm-key 15 \
    --shm-size 100
```

`--shm-size` は共有メモリのサイズを10進KB単位（1 KB = 1,000 bytes）で指定します。`--dry-run` を指定すると、共有メモリへの書き込みを行わずに受信処理を確認できます。

WINシステムの `sendt_raw` コマンドをUDP送信元として使用し、基本的な動作を確認しています。受信データが共有メモリに正常に書き込まれ、`winshm_view` で確認できることを確認しました。

### ファイル保存

`win_shm_recorder.py` は、共有メモリ上のWINブロックを分単位のWINファイルへ保存するための、実験用の簡単なレコーダーです。

```bash
python win_shm_recorder.py \
    --shm-key 15 \
    --output-dir ./win-data
```

デフォルトでは短いポーリング間隔で共有メモリを監視し、読み出しが遅れてリングバッファ上の現在位置から取り残された場合には、最新データブロックの位置まで読み出し位置をスキップします。この動作を変更したい場合は `--no-drop-if-behind` を指定します。

これらのユーティリティは、WIN共有メモリを中心とした通信経路・保存経路の実験や動作確認を目的としています。共有メモリの読み書きという本来の機能を置き換えるものではありません。

## ライセンス

本プロジェクトは **GNU General Public License v2.0 (GPL-2.0)** のもとで公開されています（東京大学地震研究所のオリジナル WIN-System のライセンスに準拠）。

## 参考文献・リンク

- ERI WINシステムHP: [https://wwweic.eri.u-tokyo.ac.jp/WIN/Jindex.html](https://wwweic.eri.u-tokyo.ac.jp/WIN/Jindex.html)
- ERI WINシステム マニュアル: [https://wwweic.eri.u-tokyo.ac.jp/WIN/man.ja/](https://wwweic.eri.u-tokyo.ac.jp/WIN/man.ja/)
- 卜部卓・束田進也, 1992. win─微小地震観測網波形験測支援のためのワークステーション・プログラム（強化版）, 日本地震学会講演予稿集1992年度秋季大会，P 41.
- 卜部 卓，1994，多チャンネル地震波形データのための共通フォーマットの提案 , 日本地震学会講演予稿集 , No. 2, P24.
