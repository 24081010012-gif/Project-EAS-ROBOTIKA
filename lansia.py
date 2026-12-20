import math
import os
import sys
import time
import urllib.request
import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import numpy as np
import serial

# ============================================================
# KONFIGURASI SERIAL ESP32 & AMBANG BATAS KESELAMATAN
# ============================================================
SERIAL_PORT = "COM3"          # Sesuaikan port ESP32 (misal 'COM3' atau '/dev/ttyUSB0')
BAUD_RATE = 115200

# Parameter Deteksi Mata Tertidur
AMBANG_EAR = 0.21             # Nilai EAR di bawah angka ini dianggap mata terpejam
DURASI_KANTUK_MAKS = 2.0      # Detik mata terpejam sebelum rem darurat aktif
DURASI_SADAR_PULIH = 1.5      # Detik mata terbuka stabil untuk melepas kunci darurat

# Parameter Deteksi Postur Bahu & Kepala Menunduk
AMBANG_MIRING_BAHU = 18.0     # Derajat kemiringan bahu maksimal yang ditoleransi
AMBANG_TUNDUK_KEPALA = 0.28   # Rasio jarak hidung-bahu minimal (lebih kecil = menunduk)

# Indeks titik landmark mata pada MediaPipe Face Landmarker
MATA_KIRI = [33, 160, 158, 133, 153, 144]
MATA_KANAN = [362, 385, 387, 263, 373, 380]

# URL Model Resmi MediaPipe Tasks
MODEL_WAJAH_PATH = "face_landmarker.task"
MODEL_WAJAH_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/latest/face_landmarker.task"
)

MODEL_POSE_PATH = "pose_landmarker_lite.task"
MODEL_POSE_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)

NAMA_JENDELA = "Sistem Keselamatan Lansia"


def siapkan_model(path_lokal, url_unduh):
    """Mengunduh file model .task secara otomatis jika belum ada di folder."""
    if not os.path.exists(path_lokal):
        print(f"[INFO] Mengunduh model {path_lokal} (hanya sekali di awal)...")
        urllib.request.urlretrieve(url_unduh, path_lokal)
        print(f"[OK] Model {path_lokal} siap digunakan.")


def hubungkan_esp32(port, baud):
    """Membuka koneksi Serial ke ESP32; masuk mode simulasi jika tidak terhubung."""
    try:
        koneksi = serial.Serial(port, baud, timeout=1)
        time.sleep(2)
        koneksi.reset_input_buffer()
        print(f"[OK] Terhubung ke ESP32 di {port} ({baud} bps)")
        return koneksi
    except serial.SerialException as e:
        print(f"[PERINGATAN] Gagal membuka {port}: {e}")
        print("[INFO] Berjalan dalam MODE SIMULASI tanpa hardware ESP32.\n")
        return None


def kirim_ke_esp32(esp, kode, keterangan):
    """Mengirim 1 byte perintah ke ESP32."""
    print(f"[SERIAL -> ESP32] '{kode}' ({keterangan})")
    if esp and esp.is_open:
        esp.write(kode.encode("utf-8"))
        esp.flush()


def bunyikan_alarm():
    """Membunyikan peringatan audio lintas sistem operasi tanpa menahan program."""
    if sys.platform.startswith("win"):
        import winsound
        winsound.Beep(1200, 150)
    else:
        print("\a", end="", flush=True)


def hitung_ear(landmarks, indeks_mata, lebar_frame, tinggi_frame):
    """Menghitung Eye Aspect Ratio (EAR) dan mengembalikan koordinat piksel mata."""
    titik = []
    titik_px = []
    for idx in indeks_mata:
        lm = landmarks[idx]
        x, y = lm.x * lebar_frame, lm.y * tinggi_frame
        titik.append(np.array([x, y]))
        titik_px.append((int(x), int(y)))

    vertikal_1 = np.linalg.norm(titik[1] - titik[5])
    vertikal_2 = np.linalg.norm(titik[2] - titik[4])
    horizontal = np.linalg.norm(titik[0] - titik[3])

    if horizontal == 0:
        return 0.0, titik_px
    ear = (vertikal_1 + vertikal_2) / (2.0 * horizontal)
    return ear, titik_px


def gambar_kontur_mata(frame, titik_px, warna):
    """Menggambar poligon dan titik kelopak mata pada tampilan kamera."""
    if len(titik_px) == 6:
        pts = np.array(titik_px, np.int32).reshape((-1, 1, 2))
        cv2.polylines(frame, [pts], isClosed=True, color=warna, thickness=1)
        for p in titik_px:
            cv2.circle(frame, p, 2, warna, -1)


def evaluasi_postur_tubuh(pose_landmarks, lebar_frame, tinggi_frame):
    """Menghitung sudut kemiringan bahu dan rasio menunduknya kepala."""
    hidung = pose_landmarks[0]
    bahu_kiri = pose_landmarks[11]
    bahu_kanan = pose_landmarks[12]

    xh, yh = hidung.x * lebar_frame, hidung.y * tinggi_frame
    x1, y1 = bahu_kiri.x * lebar_frame, bahu_kiri.y * tinggi_frame
    x2, y2 = bahu_kanan.x * lebar_frame, bahu_kanan.y * tinggi_frame

    dx = abs(x2 - x1)
    dy = abs(y2 - y1)
    sudut_bahu = math.degrees(math.atan2(dy, dx))

    lebar_bahu = math.hypot(x2 - x1, y2 - y1)
    y_tengah_bahu = (y1 + y2) / 2.0
    x_tengah_bahu = (x1 + x2) / 2.0

    rasio_kepala = (y_tengah_bahu - yh) / lebar_bahu if lebar_bahu > 0 else 1.0

    koordinat = {
        "kiri": (int(x1), int(y1)),
        "kanan": (int(x2), int(y2)),
        "tengah_bahu": (int(x_tengah_bahu), int(y_tengah_bahu)),
        "hidung": (int(xh), int(yh)),
    }
    return sudut_bahu, rasio_kepala, koordinat


def gambar_tombol_power(frame, area_tombol, robot_on, rem_aktif):
    """Menggambar tombol ON / OFF interaktif di sudut kanan atas frame."""
    x1, y1, x2, y2 = area_tombol

    if rem_aktif:
        warna_bg = (40, 40, 140)
        warna_border = (0, 0, 255)
        teks = "TERKUNCI (BAHAYA)"
        skala = 0.52
    elif robot_on:
        warna_bg = (0, 150, 0)
        warna_border = (120, 255, 120)
        teks = "ROBOT: ON"
        skala = 0.72
    else:
        warna_bg = (60, 60, 60)
        warna_border = (180, 180, 180)
        teks = "ROBOT: OFF"
        skala = 0.72

    cv2.rectangle(frame, (x1, y1), (x2, y2), warna_bg, -1)
    cv2.rectangle(frame, (x1, y1), (x2, y2), warna_border, 2)

    ukuran_teks = cv2.getTextSize(teks, cv2.FONT_HERSHEY_SIMPLEX, skala, 2)[0]
    tx = x1 + ((x2 - x1) - ukuran_teks[0]) // 2
    ty = y1 + ((y2 - y1) + ukuran_teks[1]) // 2
    cv2.putText(frame, teks, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, skala, (255, 255, 255), 2)


def buat_detektor_wajah():
    base_options = python.BaseOptions(model_asset_path=MODEL_WAJAH_PATH)
    options = vision.FaceLandmarkerOptions(
        base_options=base_options,
        running_mode=vision.RunningMode.VIDEO,
        num_faces=1,
    )
    return vision.FaceLandmarker.create_from_options(options)


def buat_detektor_pose():
    base_options = python.BaseOptions(model_asset_path=MODEL_POSE_PATH)
    options = vision.PoseLandmarkerOptions(
        base_options=base_options,
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
    )
    return vision.PoseLandmarker.create_from_options(options)


def main():
    siapkan_model(MODEL_WAJAH_PATH, MODEL_WAJAH_URL)
    siapkan_model(MODEL_POSE_PATH, MODEL_POSE_URL)

    esp = hubungkan_esp32(SERIAL_PORT, BAUD_RATE)
    kamera = cv2.VideoCapture(0)
    if not kamera.isOpened():
        print("[ERROR] Kamera tidak dapat dibuka.")
        if esp and esp.is_open:
            esp.close()
        return

    detektor_wajah = buat_detektor_wajah()
    detektor_pose = buat_detektor_pose()

    # State tombol ON/OFF dan klik mouse
    state = {
        "robot_on": False,
        "klik_tombol": False,
        "area_tombol": (420, 20, 620, 75),
    }

    def saat_mouse_diklik(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            x1, y1, x2, y2 = state["area_tombol"]
            if x1 <= x <= x2 and y1 <= y <= y2:
                state["klik_tombol"] = True

    cv2.namedWindow(NAMA_JENDELA)
    cv2.setMouseCallback(NAMA_JENDELA, saat_mouse_diklik)

    waktu_mulai = time.monotonic()
    waktu_frame_terakhir = 0
    mata_terpejam_sejak = None
    mata_terbuka_sejak = None
    waktu_alarm_terakhir = 0
    rem_aktif = False

    print("[SIAP] Sistem keselamatan lansia aktif.")
    print("Klik tombol [ROBOT: ON/OFF] di layar atau tekan ENTER untuk menyalakan/mematikan.")
    print("Kontrol Arah (saat ON): W=Maju | A=Kiri | D=Kanan | S=Mundur | Q=Keluar\n")

    try:
        while True:
            berhasil, frame = kamera.read()
            if not berhasil:
                print("[ERROR] Gagal membaca frame kamera.")
                break

            frame = cv2.flip(frame, 1)
            tinggi, lebar = frame.shape[:2]

            # Perbarui posisi tombol di sudut kanan atas sesuai lebar kamera
            state["area_tombol"] = (lebar - 215, 18, lebar - 18, 72)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

            timestamp_ms = int((time.monotonic() - waktu_mulai) * 1000)
            if timestamp_ms <= waktu_frame_terakhir:
                timestamp_ms = waktu_frame_terakhir + 1
            waktu_frame_terakhir = timestamp_ms

            hasil_wajah = detektor_wajah.detect_for_video(mp_image, timestamp_ms)
            hasil_pose = detektor_pose.detect_for_video(mp_image, timestamp_ms)

            alasan_bahaya = []
            durasi_pejam = 0.0
            ear = 0.0

            # --------------------------------------------------------
            # 1. DETEKSI MATA TERTIDUR (EAR + TIMER HITUNG MUNDUR)
            # --------------------------------------------------------
            if hasil_wajah.face_landmarks:
                landmarks = hasil_wajah.face_landmarks[0]
                ear_kiri, titik_kiri = hitung_ear(landmarks, MATA_KIRI, lebar, tinggi)
                ear_kanan, titik_kanan = hitung_ear(landmarks, MATA_KANAN, lebar, tinggi)
                ear = (ear_kiri + ear_kanan) / 2.0

                if ear < AMBANG_EAR:
                    mata_terbuka_sejak = None
                    if mata_terpejam_sejak is None:
                        mata_terpejam_sejak = time.monotonic()

                    durasi_pejam = time.monotonic() - mata_terpejam_sejak
                    if durasi_pejam >= DURASI_KANTUK_MAKS:
                        alasan_bahaya.append(f"MATA TERTIDUR ({durasi_pejam:.1f} dtk)")
                        warna_mata = (0, 0, 255)
                    else:
                        warna_mata = (0, 215, 255)
                else:
                    mata_terpejam_sejak = None
                    if mata_terbuka_sejak is None:
                        mata_terbuka_sejak = time.monotonic()
                    warna_mata = (0, 255, 0)

                gambar_kontur_mata(frame, titik_kiri, warna_mata)
                gambar_kontur_mata(frame, titik_kanan, warna_mata)

                teks_mata = f"EAR Mata: {ear:.2f}"
                if durasi_pejam > 0:
                    teks_mata += f" | Pejam: {durasi_pejam:.1f}/{DURASI_KANTUK_MAKS:.1f} dtk"
                cv2.putText(frame, teks_mata, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.72, warna_mata, 2)
            else:
                cv2.putText(
                    frame,
                    "EAR Mata: Wajah tidak terlihat",
                    (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.72,
                    (0, 165, 255),
                    2,
                )

            # --------------------------------------------------------
            # 2. DETEKSI POSTUR BAHU MIRING & KEPALA MENUNDUK
            # --------------------------------------------------------
            if hasil_pose.pose_landmarks:
                kemiringan, rasio_kepala, koor = evaluasi_postur_tubuh(
                    hasil_pose.pose_landmarks[0], lebar, tinggi
                )
                status_miring = kemiringan > AMBANG_MIRING_BAHU
                status_menunduk = rasio_kepala < AMBANG_TUNDUK_KEPALA

                if status_miring:
                    alasan_bahaya.append(f"BAHU MIRING ({kemiringan:.1f} deg)")
                if status_menunduk:
                    alasan_bahaya.append("KEPALA MENUNDUK")

                warna_bahu = (0, 0, 255) if status_miring else (0, 255, 0)
                warna_kepala = (0, 0, 255) if status_menunduk else (255, 200, 0)

                cv2.line(frame, koor["kiri"], koor["kanan"], warna_bahu, 3)
                cv2.line(frame, koor["tengah_bahu"], koor["hidung"], warna_kepala, 2)
                cv2.circle(frame, koor["hidung"], 5, warna_kepala, -1)

                cv2.putText(
                    frame,
                    f"Bahu: {kemiringan:.1f} deg | Kepala: {rasio_kepala:.2f}",
                    (20, 75),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.68,
                    warna_bahu,
                    2,
                )

            # --------------------------------------------------------
            # 3. EKSEKUSI REM DARURAT & PEMULIHAN AMAN
            # --------------------------------------------------------
            if len(alasan_bahaya) > 0:
                if not rem_aktif or state["robot_on"]:
                    kirim_ke_esp32(esp, "0", "REM DARURAT: " + " & ".join(alasan_bahaya))
                    rem_aktif = True
                    state["robot_on"] = False  # Otomatis matikan robot saat bahaya

                if time.monotonic() - waktu_alarm_terakhir > 0.8:
                    bunyikan_alarm()
                    waktu_alarm_terakhir = time.monotonic()
            elif rem_aktif:
                sudah_sadar = (
                    mata_terbuka_sejak is not None
                    and (time.monotonic() - mata_terbuka_sejak) >= DURASI_SADAR_PULIH
                )
                if sudah_sadar:
                    print("[INFO] Pengguna kembali sadar. Tekan tombol ON untuk menjalankan robot.")
                    rem_aktif = False

            # --------------------------------------------------------
            # 4. PENANGANAN TOMBOL ON/OFF & KEYBOARD
            # --------------------------------------------------------
            tombol = cv2.waitKey(1) & 0xFF
            if tombol == ord("q"):
                break

            # Toggle ON/OFF lewat klik tombol layar atau tombol ENTER (kode 13)
            if state["klik_tombol"] or tombol == 13:
                state["klik_tombol"] = False
                if rem_aktif:
                    print("[DITOLAK] Tidak dapat menyalakan robot saat kondisi BAHAYA aktif!")
                else:
                    state["robot_on"] = not state["robot_on"]
                    if state["robot_on"]:
                        kirim_ke_esp32(esp, "1", "TOMBOL ON -> ROBOT JALAN (MAJU)")
                    else:
                        kirim_ke_esp32(esp, "0", "TOMBOL OFF -> ROBOT BERHENTI")

            # Kendali arah tambahan (W/A/S/D) hanya berjalan saat ROBOT: ON dan AMAN
            peta_gerak = {
                ord("w"): ("1", "MAJU"),
                ord("a"): ("2", "BELOK KIRI"),
                ord("d"): ("3", "BELOK KANAN"),
                ord("s"): ("4", "MUNDUR"),
            }
            if tombol in peta_gerak:
                kode_baru, label_baru = peta_gerak[tombol]
                if not state["robot_on"] or rem_aktif:
                    print(f"[INFO] Nyalakan tombol ON terlebih dahulu untuk menjalankan '{label_baru}'.")
                else:
                    kirim_ke_esp32(esp, kode_baru, label_baru)

            # Spasi sebagai pintasan cepat mematikan (OFF)
            if tombol == ord(" ") and state["robot_on"]:
                state["robot_on"] = False
                kirim_ke_esp32(esp, "0", "TOMBOL OFF (SPASI) -> ROBOT BERHENTI")

            # --------------------------------------------------------
            # 5. GAMBAR UI TOMBOL & STATUS BAR
            # --------------------------------------------------------
            gambar_tombol_power(frame, state["area_tombol"], state["robot_on"], rem_aktif)

            if rem_aktif:
                teks_bawah = "REM DARURAT: " + " + ".join(
                    alasan_bahaya if alasan_bahaya else ["MEMULIHKAN KESADARAN..."]
                )
                warna_bawah = (0, 0, 255)
            elif state["robot_on"]:
                teks_bawah = "STATUS: AMAN | ROBOT BERJALAN (Klik OFF / ENTER untuk berhenti)"
                warna_bawah = (0, 255, 0)
            else:
                teks_bawah = "STATUS: SIAGA (OFF) | Klik [ROBOT: ON] / ENTER untuk mulai"
                warna_bawah = (200, 200, 200)

            cv2.putText(frame, teks_bawah, (20, tinggi - 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, warna_bawah, 2)
            cv2.imshow(NAMA_JENDELA, frame)

    except KeyboardInterrupt:
        print("\n[INFO] Program dihentikan oleh pengguna.")
    finally:
        kirim_ke_esp32(esp, "0", "BERHENTI AMAN")
        detektor_wajah.close()
        detektor_pose.close()
        kamera.release()
        cv2.destroyAllWindows()
        if esp and esp.is_open:
            esp.close()


if __name__ == "__main__":
    main()