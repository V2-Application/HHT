# HHT User Management System — Complete Setup Guide

## System Overview

```
┌─────────────────────────────────────────────────┐
│  Android App (Kotlin · MVVM)                     │
│  ├── DC IT Infra Manager Flow (9 screens)        │
│  └── Team Lead Flow (9 screens)                  │
└─────────────────┬───────────────────────────────┘
                  │  REST API (JWT · HTTPS)
┌─────────────────▼───────────────────────────────┐
│  Flask Backend (Python 3.10+)                    │
│  ├── 25 REST endpoints                           │
│  ├── SQLite database (hht.db)                    │
│  └── JWT authentication                          │
└─────────────────────────────────────────────────┘
```

---

## Part 1 — Backend Setup

### Requirements
- Python 3.10 or higher
- pip
- Any Linux/Windows/Mac server or VM reachable by Android devices on same network

### Step 1 — Install dependencies
```bash
cd hht-system/backend
pip install -r requirements.txt
```

### Step 2 — Configure environment
```bash
cp .env.example .env
# Edit .env and set a strong JWT_SECRET value
```

### Step 3 — Initialise database + seed data
```bash
python database.py
# Output: ✅ Seed data inserted  ✅ Database initialised
```

### Step 4 — Run the server
```bash
python app.py
# Server starts on http://0.0.0.0:5000
```

### Step 5 — (Production) Run with gunicorn
```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

### Step 6 — (Optional) Run as systemd service on Linux
```ini
# /etc/systemd/system/hht-backend.service
[Unit]
Description=HHT User Management Backend
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/opt/hht-system/backend
ExecStart=/usr/local/bin/gunicorn -w 4 -b 0.0.0.0:5000 app:app
Restart=always
Environment=JWT_SECRET=your_secret_here

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl enable hht-backend
sudo systemctl start hht-backend
```

### Default Login Credentials

| Role           | Username       | Password  |
|----------------|---------------|-----------|
| Infra Manager  | INFRA_MGR_01  | infra123  |
| Team Lead MSA  | TL_MSA_001    | tl123     |
| Team Lead Floor| TL_FLOOR_001  | tl123     |
| Team Lead Pack | TL_PACK_001   | tl123     |
| Team Lead Disp | TL_DISP_001   | tl123     |

> **Change all passwords** in `database.py` before production use.

---

## Part 2 — Android App Setup

### Requirements
- Android Studio Hedgehog (2023.1.1) or newer
- JDK 17
- Android SDK API 34
- A device or emulator running Android 8.0+

### Step 1 — Open project in Android Studio
```
File → Open → select hht-system/android/
```

### Step 2 — Add font files
Download from Google Fonts and place in `app/src/main/res/font/`:
- `dm_sans.ttf`         → https://fonts.google.com/specimen/DM+Sans
- `dm_sans_bold.ttf`
- `space_mono.ttf`      → https://fonts.google.com/specimen/Space+Mono
- `space_mono_bold.ttf`

### Step 3 — Set your server IP address
Edit `app/build.gradle`:
```groovy
// For emulator testing (localhost):
buildConfigField "String", "BASE_URL", '"http://10.0.2.2:5000"'

// For real device on same WiFi:
buildConfigField "String", "BASE_URL", '"http://192.168.1.XXX:5000"'

// For production with domain:
buildConfigField "String", "BASE_URL", '"https://your-domain.com"'
```
Replace `192.168.1.XXX` with your server's actual local IP (run `hostname -I` on the server).

### Step 4 — Sync Gradle
Click **"Sync Project with Gradle Files"** in Android Studio.

### Step 5 — Build and run
- Connect Android device via USB (enable Developer Options + USB Debugging)
- Or use an emulator (AVD Manager → Pixel 6 API 34)
- Press **▶ Run** or `Shift+F10`

### Step 6 — Install APK on warehouse devices
```bash
# Build release APK
./gradlew assembleRelease

# Install via ADB
adb install app/build/outputs/apk/release/app-release.apk
```

---

## Part 3 — API Reference

### Authentication
All endpoints except `/api/auth/login` require:
```
Authorization: Bearer <JWT_TOKEN>
```

### Endpoint Summary

| Method | Endpoint                        | Role      | Description                  |
|--------|---------------------------------|-----------|------------------------------|
| POST   | /api/auth/login                 | Any       | Login, get JWT token         |
| GET    | /api/auth/me                    | Any       | Get current user info        |
| GET    | /api/sections                   | Any       | List all sections            |
| GET    | /api/employees?section_id=      | Any       | List employees               |
| GET    | /api/devices?status=AVAILABLE   | Any       | List devices                 |
| GET    | /api/devices/scan/{barcode}     | Any       | Lookup device by barcode     |
| GET    | /api/devices/lookup/{device_no} | Any       | Lookup device by number      |
| POST   | /api/allocations                | INFRA     | Allocate HHTs to TL          |
| GET    | /api/allocations?date=          | Any       | List allocations             |
| POST   | /api/transactions/issue         | TL/INFRA  | Issue HHT to employee        |
| POST   | /api/transactions/return        | TL/INFRA  | Return HHT from employee     |
| GET    | /api/transactions?date=&status= | Any       | List transactions            |
| POST   | /api/tl-returns                 | INFRA     | Receive HHT back from TL     |
| GET    | /api/tl-returns/overview        | INFRA     | TL return status overview    |
| GET    | /api/dashboard/infra            | INFRA     | Infra KPI dashboard          |
| GET    | /api/dashboard/tl               | TL        | Team lead KPI dashboard      |
| GET    | /api/alerts?type=CRITICAL       | Any       | Get alerts                   |
| GET    | /api/alerts/summary             | Any       | Alert counts summary         |
| PATCH  | /api/alerts/{id}/resolve        | INFRA     | Resolve an alert             |
| POST   | /api/alerts/generate            | INFRA     | Auto-generate overdue alerts |

### Example: Issue HHT
```bash
# Step 1 — Login
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"TL_MSA_001","password":"tl123"}'
# → {"success":true,"data":{"token":"eyJ...","user":{...}}}

# Step 2 — Issue HHT
curl -X POST http://localhost:5000/api/transactions/issue \
  -H "Authorization: Bearer eyJ..." \
  -H "Content-Type: application/json" \
  -d '{"device_id":"DEV006","employee_id":"EMP001","section_id":"SEC001","shift":"MO"}'
# → {"success":true,"data":{"doc_no":"ZTXN...","device_no":"HHT-0006",...}}
```

---

## Part 4 — Daily Operations Workflow

```
MORNING (08:00)
  1. IT Infra Manager logs into app
  2. Opens "Allocate HHTs to Section TL"
  3. Selects Section + TL + Shift + Quantity
  4. Confirms → SAP doc generated
  5. Repeat for each section

  Team Lead receives notification of pool
  6. TL logs in → sees allocated count
  7. Opens "Issue HHT to Employee"
  8. Selects employee → scans/enters HHT
  9. Confirms → transaction recorded

EVENING (20:00)
  10. Employees return HHTs to TL
  11. TL opens "Return HHT" → scans device
  12. Confirms → status updates to RETURNED
  13. System auto-generates alerts for unreturned devices
      (call POST /api/alerts/generate at 20:00 via cron)

  14. IT Infra Manager receives devices back from TLs
  15. Opens "Return HHT from TL" → scans device
  16. Sets condition (OK/Faulty/Repair) → confirms
  17. Views Bulk Return Overview to check all TLs cleared
```

### Cron job for end-of-day alerts (Linux)
```bash
# Add to crontab: crontab -e
0 20 * * * curl -s -X POST http://localhost:5000/api/alerts/generate \
  -H "Authorization: Bearer <INFRA_JWT_TOKEN>" \
  -H "Content-Type: application/json"
```

---

## Part 5 — Project File Structure

```
hht-system/
├── backend/
│   ├── app.py              ← Main Flask app (25 endpoints)
│   ├── database.py         ← Schema + seed data
│   ├── requirements.txt    ← 4 Python packages
│   ├── .env.example        ← Environment config template
│   └── hht.db              ← SQLite database (auto-created)
│
└── android/
    ├── build.gradle            ← Root build config
    ├── settings.gradle
    ├── gradle.properties
    └── app/
        ├── build.gradle        ← App dependencies + BASE_URL config
        └── src/main/
            ├── AndroidManifest.xml
            ├── java/com/hht/mgmt/
            │   ├── MainActivity.kt
            │   ├── HhtApplication.kt       ← Auto-sync on reconnect
            │   ├── api/
            │   │   ├── HhtApiService.kt    ← 25 Retrofit endpoints
            │   │   └── RetrofitClient.kt   ← JWT interceptor
            │   ├── db/
            │   │   └── HhtDatabase.kt      ← Room offline queue
            │   ├── model/
            │   │   └── Models.kt           ← All data models
            │   ├── repository/
            │   │   └── HhtRepository.kt    ← Single source of truth
            │   ├── util/
            │   │   ├── SessionManager.kt   ← DataStore JWT storage
            │   │   └── NetworkConnectivityObserver.kt
            │   ├── viewmodel/
            │   │   └── ViewModels.kt       ← 9 ViewModels
            │   └── ui/
            │       ├── login/LoginFragment.kt
            │       ├── home/InfraHomeFragment.kt
            │       ├── home/TlHomeFragment.kt
            │       ├── issue/AllocationFragment.kt
            │       ├── issue/AllocConfirmFragment.kt
            │       ├── issue/IssueFragment.kt
            │       ├── issue/IssueConfirmFragment.kt
            │       ├── returnhht/TlReturnFragment.kt
            │       ├── returnhht/TlEmpReturnFragment.kt
            │       ├── returnhht/ReturnConfirmFragment.kt
            │       ├── returnhht/BulkReturnOverviewFragment.kt
            │       ├── dashboard/InfraDashboardFragment.kt
            │       ├── status/StatusFragment.kt
            │       └── alerts/AlertsFragment.kt
            └── res/
                ├── layout/         ← 18 screen XML layouts
                ├── navigation/     ← nav_graph.xml (all routes)
                ├── values/         ← colors, strings, themes, dimens
                ├── drawable/       ← all shape backgrounds + icons
                ├── color/          ← state-list color selectors
                └── font/           ← DM Sans + Space Mono (add manually)
```

---

## Part 6 — Troubleshooting

| Problem | Solution |
|---------|----------|
| "No connection to server" | Check BASE_URL in build.gradle matches server IP. Ensure server is running. |
| "Invalid credentials"     | Check username/password. Run `python database.py` to re-seed. |
| "Device not found"        | Barcode doesn't match any device. Check `devices` table in hht.db. |
| "HHT already issued"      | Device has open transaction. Use Return flow first. |
| Font missing (app crash)  | Add dm_sans.ttf and space_mono.ttf to res/font/. |
| Offline sync not working  | Check Room DB. Verify network callback fires. |
| Emulator can't reach server | Use `10.0.2.2` as BASE_URL, not `localhost` or `127.0.0.1`. |
| Release APK too large     | Enable ProGuard in build.gradle: `minifyEnabled true`. |

---

## Part 7 — Security Checklist (Before Go-Live)

- [ ] Change all default passwords in `database.py`
- [ ] Set a strong `JWT_SECRET` in `.env` (minimum 32 random characters)
- [ ] Enable HTTPS on the backend (use nginx + Let's Encrypt)
- [ ] Update `android:usesCleartextTraffic="false"` in AndroidManifest once HTTPS is set
- [ ] Remove `BuildConfig.DEBUG` logging in production
- [ ] Run backend behind firewall — only allow port 5000 from warehouse network
- [ ] Schedule daily database backup: `cp hht.db hht_backup_$(date +%Y%m%d).db`
