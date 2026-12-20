import time
import serial
import speech_recognition as sr

# ============================================================
# KONFIGURASI SERIAL ESP32
# ============================================================
# Windows: cek di Device Manager (misal 'COM3', 'COM4')
# Linux / Raspberry Pi: biasanya '/dev/ttyUSB0' atau '/dev/ttyACM0'
SERIAL_PORT = "COM3"
BAUD_RATE = 115200

# Pemetaan kata kunci suara ke protokol karakter ESP32
DAFTAR_PERINTAH = [
    ("0", ["berhenti", "stop", "diam", "rem"]),
    ("5", ["putar balik", "balik arah", "putar"]),
    ("1", ["maju", "jalan", "lurus"]),
    ("2", ["kiri", "belok kiri"]),
    ("3", ["kanan", "belok kanan"]),
    ("4", ["mundur", "kebelakang", "ke belakang"]),
]


def hubungkan_esp32(port, baud):
    """Membuka koneksi Serial ke ESP32. Masuk mode simulasi jika port tidak ditemukan."""
    try:
        koneksi = serial.Serial(port, baud, timeout=1)
        time.sleep(2)  # Tunggu ESP32 selesai reset setelah port dibuka
        koneksi.reset_input_buffer()
        print(f"[OK] Terhubung ke ESP32 pada {port} ({baud} bps)")
        return koneksi
    except serial.SerialException as e:
        print(f"[PERINGATAN] Gagal membuka {port}: {e}")
        print("[INFO] Berjalan dalam MODE SIMULASI (tanpa hardware ESP32).\n")
        return None


def kirim_perintah(esp, kode, label):
    """Mengirim 1 karakter perintah ke ESP32 dan membaca balasan Serial."""
    print(f"--> EKSEKUSI: {label} (Kirim '{kode}')")
    if esp and esp.is_open:
        esp.write(kode.encode("utf-8"))
        esp.flush()
        time.sleep(0.05)
        while esp.in_waiting > 0:
            respon = esp.readline().decode("utf-8", errors="ignore").strip()
            if respon:
                print(f"    [ESP32]: {respon}")


def terjemahkan_suara(teks):
    """Mencocokkan teks hasil pengenalan suara dengan kode perintah robot."""
    teks = teks.lower().strip()
    for kode, kata_kunci in DAFTAR_PERINTAH:
        for kata in kata_kunci:
            if kata in teks:
                return kode, kata.upper()
    return None, None


def main():
    esp = hubungkan_esp32(SERIAL_PORT, BAUD_RATE)

    recognizer = sr.Recognizer()
    # Percepat respons deteksi akhir kalimat agar perintah segera dikirim
    recognizer.pause_threshold = 0.6
    recognizer.non_speaking_duration = 0.4

    try:
        with sr.Microphone() as source:
            print("[INFO] Mengkalibrasi kebisingan ruangan selama 1 detik... Harap tenang.")
            recognizer.adjust_for_ambient_noise(source, duration=1)
            print("[SIAP] Ucapkan perintah: Maju, Kiri, Kanan, Mundur, Putar Balik, atau Berhenti.")
            print("       Tekan Ctrl+C untuk keluar.\n")

            while True:
                try:
                    print("Mendengarkan...", end="\r")
                    audio = recognizer.listen(source, timeout=5, phrase_time_limit=3)

                    # Mengenali suara dalam Bahasa Indonesia (membutuhkan koneksi internet)
                    hasil_teks = recognizer.recognize_google(audio, language="id-ID")
                    print(f"Terdeteksi suara : \"{hasil_teks}\"")

                    kode, label = terjemahkan_suara(hasil_teks)
                    if kode is not None:
                        kirim_perintah(esp, kode, label)
                    else:
                        print("    [INFO] Kata tidak dikenali sebagai perintah gerak.")

                except sr.WaitTimeoutError:
                    continue
                except sr.UnknownValueError:
                    # Suara tidak jelas / hanya noise lingkungan
                    continue
                except sr.RequestError as e:
                    print(f"\n[ERROR] Layanan pengenal suara tidak terjangkau (cek internet): {e}")
                    kirim_perintah(esp, "0", "BERHENTI DARURAT (KONEKSI TERPUTUS)")
                    time.sleep(2)

    except KeyboardInterrupt:
        print("\n[KELUAR] Menghentikan robot dan menutup program...")
    finally:
        # Pastikan motor selalu dimatikan sebelum program ditutup
        kirim_perintah(esp, "0", "BERHENTI AMAN")
        if esp and esp.is_open:
            esp.close()


if __name__ == "__main__":
    main()