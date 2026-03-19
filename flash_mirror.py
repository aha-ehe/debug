import cv2
import av
import subprocess
import threading
import time
import os
import sys

# ==========================================
# KONFIGURASI PENGGUNA
# ==========================================
ADB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "adb.exe")
RESIZE_SCALE = 0.5  # Skala resolusi (0.5 = 360x640 dari 720x1280)
BIT_RATE = "2M"
RESOLUTION = "720x1280"

# Global variables untuk threading
latest_frame = None
frame_lock = threading.Lock()
running = True

def adb_stream_worker():
    """
    Background thread untuk menjalankan ADB, membaca stream stdout (H.264),
    dan mendecode-nya menggunakan PyAV.
    """
    global latest_frame, running

    # Pastikan adb.exe ada di folder yang sama (untuk Windows)
    if not os.path.exists(ADB_PATH) and sys.platform == "win32":
        print(f"[ERROR] {ADB_PATH} tidak ditemukan!")
        print("Pastikan adb.exe, AdbWinApi.dll, dan AdbWinUsbApi.dll ada di folder yang sama dengan script ini.")
        running = False
        return

    # Perintah ADB (sesuai spesifikasi)
    # --output-format=h264 --size 720x1280 --bit-rate 2M -
    adb_cmd = [
        ADB_PATH if sys.platform == "win32" else "adb", # Fallback ke 'adb' biasa jika bukan Windows untuk testing
        "shell",
        "screenrecord",
        "--output-format=h264",
        "--size", RESOLUTION,
        "--bit-rate", BIT_RATE,
        "-"
    ]

    print("[INFO] Memulai ADB screenrecord...")

    try:
        # Menjalankan ADB subprocess
        # stdout=subprocess.PIPE untuk menangkap output stream
        # stderr=subprocess.DEVNULL untuk mengabaikan error log adb
        process = subprocess.Popen(
            adb_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=10**8  # Buffer besar untuk video stream
        )
    except Exception as e:
        print(f"[ERROR] Gagal menjalankan ADB: {e}")
        running = False
        return

    try:
        # Membuka stream stdout menggunakan PyAV
        # format='h264' karena kita tahu format outputnya
        container = av.open(process.stdout, format='h264')

        # Iterasi setiap frame yang didownload dan didecode
        for frame in container.decode(video=0):
            if not running:
                break

            # Konversi frame PyAV ke format numpy array (BGR untuk OpenCV)
            img = frame.to_ndarray(format='bgr24')

            # Resize frame sesuai kebutuhan untuk meringankan beban rendering CPU (dilakukan di background thread agar jalan pada fps video saja)
            if RESIZE_SCALE != 1.0:
                h, w = img.shape[:2]
                new_w = int(w * RESIZE_SCALE)
                new_h = int(h * RESIZE_SCALE)
                img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

            # Simpan frame terbaru dengan Lock agar thread-safe
            with frame_lock:
                latest_frame = img

    except av.AVError as e:
        # PyAV mungkin melempar error saat stream terputus tiba-tiba
        print(f"[INFO] Stream selesai atau terputus: {e}")
    except Exception as e:
        print(f"[ERROR] Kesalahan saat decoding: {e}")
    finally:
        # Clean up: Kill proses ADB saat loop selesai atau error
        print("[INFO] Menghentikan proses ADB...")
        process.kill()
        process.wait()
        running = False

def main():
    global latest_frame, running

    print("[INFO] Menjalankan Flash-Mirror...")

    # Mulai thread decoder
    decoder_thread = threading.Thread(target=adb_stream_worker, daemon=True)
    decoder_thread.start()

    print("[INFO] Menunggu stream dimulai... (Tekan 'q' pada jendela video untuk keluar)")

    # Beri waktu sejenak agar ADB dan PyAV mulai bekerja
    time.sleep(2)

    if not running:
        print("[ERROR] Proses dihentikan karena kesalahan saat inisialisasi.")
        return

    window_name = "Flash-Mirror (Itel A50)"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)

    last_shown_frame_id = id(None)

    try:
        while running:
            # Mengambil frame terbaru dari background thread
            with frame_lock:
                frame_to_show = latest_frame

            if frame_to_show is not None and id(frame_to_show) != last_shown_frame_id:
                # Tampilkan ke layar hanya jika ada frame baru
                cv2.imshow(window_name, frame_to_show)
                last_shown_frame_id = id(frame_to_show)

            # WaitKey(1) memberi waktu 1ms bagi OpenCV untuk mengurus event GUI-nya
            # dan mendeteksi tekanan tombol
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                print("[INFO] Tombol 'q' ditekan. Keluar dari program...")
                running = False
                break

            # Sedikit sleep untuk mengurangi penggunaan CPU di main thread jika frame belum ada
            if frame_to_show is None:
                time.sleep(0.01)

    except KeyboardInterrupt:
        print("\n[INFO] Dihentikan oleh pengguna (Ctrl+C).")
        running = False
    finally:
        # Cleanup
        running = False
        decoder_thread.join(timeout=3.0)
        cv2.destroyAllWindows()
        print("[INFO] Flash-Mirror berhasil ditutup secara clean.")

if __name__ == "__main__":
    main()
