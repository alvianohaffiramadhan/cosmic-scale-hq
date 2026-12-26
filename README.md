# Cosmic Scale HQ — Continuous Zoom-Out (9:16, 1080×1920, 24 FPS)

Pipeline produksi video vertikal **45 detik (1080 frame)** bertema *"Cosmic Scale Comparison: Continuous Zoom-Out"* (edisi refleksi tadabbur alam untuk kanal Islami **alvdeen**) menggunakan **Blender Python (`bpy`, EEVEE Next, `AgX High Contrast`)**, tekstur resolusi tinggi NASA / Solar System Scope, generator HUD Pillow, dan FFmpeg.

---

## Eksekusi Cepat 1 Baris di Kaggle (2× Tesla T4)

### 1. Preview QC Cepat (8 Key Frame + `contact_sheet.jpg`)
```bash
python3 scripts/download_assets.py && python3 scripts/render_kaggle.py --preview --output-dir /kaggle/working/frames
```
Output QC akan tersimpan di `/kaggle/working/contact_sheet.jpg` (berisi detik `2, 6, 11, 18, 25, 33, 40, 44`).

### 2. Full Render (Auto-Resume) + Build Video Final
```bash
python3 scripts/download_assets.py && python3 scripts/render_kaggle.py --output-dir /kaggle/working/frames && python3 scripts/generate_hud.py && bash build_video.sh
```
Video final tersimpan di `output/cosmic_scale_alvdeen_final.mp4`.

---

## Struktur Repositori

```text
cosmic-scale-hq/
├── scripts/
│   ├── download_assets.py   # Unduh tekstur Bumi/Bulan/Matahari (CC0/public domain) + fallback aman offline
│   ├── generate_scene.py    # Bangun 7 lapisan skala eksponensial (universe_root.scale) + AgX High Contrast
│   ├── render_kaggle.py     # Runner Kaggle GPU (auto-resume + --preview contact_sheet.jpg)
│   └── generate_hud.py      # Overlay PNG transparan: pengukur skala, hook badge, & tipografi tadabbur
├── assets/
│   ├── logos/               # Opsional: logo_antigravity.png, logo_blender.png, logo_nasa.png
│   ├── textures/            # Target unduhan tekstur high-res (otomatis dibuat)
│   └── subtitles.ass        # Subtitle VO 1 baris (420 px dari bawah; berhenti di t=40.0s)
├── build_video.sh           # Kompositor FFmpeg (loop seamless, grading, grain, VO sidechain ducking)
└── README.md
```

---

## Aset Opsional (Drop-in)

- **Logo Hook Badge (`assets/logos/`)**:
  Letakkan `logo_antigravity.png`, `logo_blender.png`, dan `logo_nasa.png`. Jika belum ada, `generate_hud.py` otomatis membuat badge teks minimalis di kapsul gelap `rgba(0,0,0,0.32)` pada safe zone atas (`180 px`).
- **Audio (`assets/`)**:
  - `assets/vo_cosmic.mp3` (~43 detik; otomatis di-pad & fade-out di 2 detik terakhir).
  - `assets/bgm_drone.mp3` (otomatis kena sidechain ducking di bawah VO; jika tidak ada, `build_video.sh` membuat drone sintetis halus).
  - `assets/sfx_whoosh.mp3` (opsional, SFX transisi).

---

## Timeline Skala (1080×1920, 24 FPS, 45s)

| Waktu | Skala | Deskripsi Visual |
| :--- | :--- | :--- |
| `0–4s` | `0,02 m` | Close-up kelereng kaca (`Transmission 1.0`, `IOR 1.5`, `Roughness 0.02`, DoF bokeh) di atas meja kayu balkon |
| `4–9s` | `120 m` | Pullback memperlihatkan puncak gedung pencakar langit kaca & blok kota malam lampu hangat |
| `9–15s` | `100 km` | Garis pantai, awan tipis transparan, kelengkungan atmosfer biru terlihat sejak `t=11s` |
| `15–22s` | `12.742 km` | Planet Bumi utuh + city lights sisi malam + terminator senja + Bulan |
| `22–29s` | `1,39 Jt km` | Matahari plasma terkendali + cincin orbit planet bagian dalam |
| `29–36s` | `12 Miliar km` | Tata Surya menyusut ke kabut nebula volumetrik redup |
| `36–45s` | `100.000 ly → ∞` | Bima Sakti spiral 3D menyusut ke Cosmic Web galaksi jauh + overlay tadabbur (`39.5–43.5s`) + seamless loop (`42.5–45.0s`) |
