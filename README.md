# Sistem Deteksi Mengantuk Pengendara Mobil Lansia Berbasis Visi Komputer dan Mikrokontroler

Purwarupa sistem pemantauan keselamatan pengendara mobil lansia berbasis *computer vision* (MediaPipe & OpenCV), kendali suara berbahasa Indonesia, serta aktuator kendaraan beroda penggerak diferensial menggunakan mikrokontroler **ESP32** dan driver motor **L298N**.

## Fitur Utama
- **Deteksi Mata Tertidur (EAR)**: Memantau *Eye Aspect Ratio* menggunakan `MediaPipe Face Landmarker` (`AMBANG_EAR = 0.21`, `DURASI_KANTUK_MAKS = 2.0` detik).
- **Deteksi Postur Berbahaya**: Memantau sudut kemiringan bahu (`> 18.0°`) dan rasio kepala menunduk (`< 0.28`) menggunakan `MediaPipe Pose Landmarker Lite`.
- **Rem Darurat & Pemulihan Aman**: Mengirim perintah serial `'0'` (`115200` bps) ke ESP32, membunyikan alarm audio, serta mengunci gerak hingga mata pengemudi terbuka stabil selama `1.5` detik.
- **Kendali Suara (`kontrol_suara.py`)**: Menerjemahkan perintah suara Bahasa Indonesia (`maju`, `kiri`, `kanan`, `mundur`, `putar balik`, `berhenti`) ke protokol karakter serial `'0'`–`'5'`.
- **Mode Simulasi**: Tetap dapat dijalankan untuk pengujian visi komputer dan suara meskipun perangkat keras ESP32 belum terhubung ke port serial (`COM3`).

## Struktur Folder
- `lansia.py` — Aplikasi utama visi komputer, deteksi kantuk/postur, GUI OpenCV, dan kontrol manual (`W/A/S/D/Enter/Space/Q`).
- `kontrol_suara.py` — Modul kendali suara Bahasa Indonesia (`SpeechRecognition`).
- `arduino/arduino.ino` — Firmware ESP32 (Arduino Core v3.x) pengendali driver motor L298N.
- `Robot/Robot.ino` — Firmware generasi awal sebagai referensi pengembangan.
- `face_landmarker.task` & `pose_landmarker_lite.task` — Model MediaPipe Tasks.
- `requirements.txt` — Daftar dependensi Python utama.
- `Draft Paper.pdf` — Draf artikel ilmiah format JIFOSI.
- `Video Demo Realtime.mp4` — Video dokumentasi uji coba sistem secara waktu nyata.

## Cara Menjalankan
1. Aktifkan *virtual environment* dan pasang dependensi:
   ```bash
   pip install -r requirements.txt
   ```
   *(Untuk `kontrol_suara.py`, pasang juga `SpeechRecognition` dan `PyAudio`.)*
2. Unggah `arduino/arduino.ino` ke ESP32 (baud rate `115200` bps), lalu sesuaikan `SERIAL_PORT` di `lansia.py` / `kontrol_suara.py` (default `COM3`).
3. Jalankan program utama:
   ```bash
   python lansia.py
   ```
