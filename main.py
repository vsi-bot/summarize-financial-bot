"""Summarize Financial Bot — ringkasan mingguan kinerja keuangan emiten (IHSG, per sektor, antarsektor).

Pemakaian:
  python main.py run                    # cek pembaruan; bila ada, kirim ke Discord sekarang
  python main.py run --send-at 13:00    # siapkan dulu, kirim tepat jam 13.00 WIB
  python main.py run --force            # kirim walau tidak ada pembaruan
  python main.py preview                # buat tabel & narasi tanpa mengirim (hasil di .work/out)
"""
import argparse
import json
import logging

from summarizer import pipeline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "preview"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--send-at", default=None, help="jam kirim WIB, mis. 13:00")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    res = pipeline.run(force=a.force or a.cmd == "preview", send=a.cmd == "run", send_at=a.send_at)
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
