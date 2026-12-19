# Chạy TradingAgents trên Raspberry Pi 4

Pi chạy 24/7: bot Telegram, giao diện web (`tradingagents ui`) và các routine morning/evening/rank-watch theo lịch.
Pi chỉ phân tích và xuất báo cáo, **không đặt lệnh**. Mỗi 5 phút Pi tự kéo commit mới của `vn-market`, cài lại,
khởi động lại; nếu hỏng thì quay về commit trước và báo Telegram.

Các unit systemd giả định repo nằm ở `~/TradingAgents` (xem mục "Đổi đường dẫn").

## Cài đặt

1. Cài Raspberry Pi OS Lite (64-bit) bằng Raspberry Pi Imager. Trong **Edit settings**: đặt hostname, người dùng,
   múi giờ `Asia/Ho_Chi_Minh`, bật SSH chỉ với public key. Nên dùng SSD qua USB 3; nếu chỉ có thẻ SD thì dùng
   thẻ loại High Endurance và làm thêm mục "Giảm ghi lên thẻ SD" bên dưới.
2. Cài gói và Node 22:

   ```bash
   sudo apt update
   sudo apt install git python3-venv chromium
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
   sudo apt install nodejs
   ```

3. Cài `cloudflared` (gói `.deb` arm64 từ trang phát hành của Cloudflare).
4. Clone repo và tạo venv:

   ```bash
   git clone <url-repo> ~/TradingAgents
   cd ~/TradingAgents
   git checkout vn-market
   python3 -m venv .venv
   .venv/bin/pip install -e ".[ui]"
   (cd ui && npm ci && npm run build)
   ```

   Extra `ui` (fastapi/uvicorn) và bản build của `ui/` (Node 22) phải có trước khi bật unit, nếu không
   `tradingagents ui` thoát lỗi và `tradingagents-ui.service` chạy lại liên tục. Lần `pip install -e .` của deploy
   về sau giữ nguyên các extra đã cài.

5. Chép `.env` vào `~/TradingAgents/.env` (khoá API, token Telegram, ...), rồi `chmod 600 ~/TradingAgents/.env`.
   Không commit file này. `.env` chép từ Mac có thể còn đường dẫn kiểu `/Users/...`: sửa
   `TRADINGAGENTS_FINAL_REPORTS_DIR` thành `/home/<user>/.tradingagents/final_reports`, và comment
   `TRADINGAGENTS_DOCGRAPH_URL`/`TRADINGAGENTS_DOCGRAPH_DIR` cho đến khi có máy DocGraph (khi đó chỉ đặt URL).

## Đăng nhập TCBS

Đăng nhập TCBS một lần trên Pi bằng API key + OTP (không cần trình duyệt), hoặc trên giao diện web; làm lại khi
phiên hết hạn:

```bash
cd ~/TradingAgents && .venv/bin/tradingagents login tcbs
```

Nếu trên Mac dùng `tradingagents login claude`/`chatgpt` thay vì khoá trong `.env`, có thể phải đăng nhập lại trên Pi.

## Chép dữ liệu từ Mac

Trên Mac, chép dữ liệu sang Pi, bỏ thư mục `cache/`:

```bash
rsync -av --exclude 'cache/' ~/.tradingagents/ pi@<ten-pi>:~/.tradingagents/
```

## Tắt trên Mac

Để Mac và Pi không chạy trùng:

```bash
tradingagents down
```

Rồi tắt các lịch (launchd/cron) của morning, evening, rank-watch trên Mac.

## Cloudflare Tunnel

Làm mục "Cloudflare Access" bên dưới **trước**, để tên miền không lúc nào mở ra mà chưa có Access.

Tạo tunnel trên dashboard (Zero Trust → Networks → Tunnels → Create → Cloudflared, ví dụ tên `ta-pi`), rồi trên Pi:

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' \
  | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt update && sudo apt install -y cloudflared
sudo cloudflared service install <token-từ-dashboard>
```

Token là secret: không commit, không dán vào chat. Ở tab **Public Hostname** của tunnel, trỏ `ta.example.com` về
service `HTTP` `127.0.0.1:8700`. Server giao diện chỉ nghe trên `127.0.0.1`; chỉ tunnel mới ra ngoài được.

## Cloudflare Access

1. Trong Zero Trust (Access → Applications → Add → Self-hosted), tạo Access application cho `ta.example.com`.
2. Policy: **Allow**, Include → Emails = đúng email của bạn; không thêm quy tắc nào khác.
3. Chép team name (phần `<team>` của `<team>.cloudflareaccess.com`) và AUD tag (trang Overview của application)
   vào `.env`:

   ```
   TRADINGAGENTS_UI_ALLOWED_HOSTS=ta.example.com
   TRADINGAGENTS_CF_ACCESS_TEAM=<ten-team>
   TRADINGAGENTS_CF_ACCESS_AUD=<aud-tag>
   ```

Với tên miền công khai, app kiểm JWT của Access; thiếu hoặc sai JWT sẽ bị trả 403. Kiểm nhanh trên Pi sau khi bật unit:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8700/                          # 200
curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: ta.example.com' http://127.0.0.1:8700/  # 403
```

## Bật unit

```bash
loginctl enable-linger $USER
mkdir -p ~/.config/systemd/user
cp ~/TradingAgents/deploy/pi/systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now tradingagents-telegram.service tradingagents-ui.service \
  tradingagents-deploy.timer tradingagents-morning.timer tradingagents-evening.timer \
  tradingagents-rank-watch.timer
```

## Giảm ghi lên thẻ SD

Chỉ cần khi chạy trên thẻ SD. Log hệ thống và cache dữ liệu là phần ghi nhiều nhất; đưa chúng lên RAM:

```bash
# journald trên RAM (mất log cũ khi reboot; deploy.log và báo cáo vẫn trên thẻ)
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=64M\n' | sudo tee /etc/systemd/journald.conf.d/ram.conf
sudo systemctl restart systemd-journald

# swap: nếu `swapon --show` có /var/swap thì chuyển sang zram
sudo systemctl disable --now dphys-swapfile 2>/dev/null; sudo apt install -y zram-tools

# kiểm tra: / có noatime, /tmp là tmpfs
grep ' / ' /etc/fstab; findmnt /tmp
```

Cache dữ liệu lên RAM (`/run/user/<uid>` là tmpfs, có sau `loginctl enable-linger`; xem uid bằng `id -u`), thêm vào `.env`:

```
TRADINGAGENTS_CACHE_DIR=/run/user/1000/ta-cache
```

Thẻ SD sớm muộn cũng hỏng: sao lưu định kỳ từ Mac (code đã có trên GitHub, chỉ cần dữ liệu và `.env`):

```bash
rsync -av --exclude 'cache/' <user>@ta-pi.local:~/.tradingagents/ ~/pi-backup/tradingagents/
scp <user>@ta-pi.local:~/TradingAgents/.env ~/pi-backup/
```

## Xem log

```bash
journalctl --user -u tradingagents-telegram -f
journalctl --user -u tradingagents-ui -f
journalctl --user -u tradingagents-deploy
systemctl --user list-timers
```

Log của deploy còn nằm trong file `deploy.log`.

## Quay về commit trước bằng tay

Trước hết dừng timer deploy, nếu không trong vòng 5 phút nó sẽ đưa HEAD về lại `origin/vn-market`
(hoặc thêm SHA hỏng vào `deploy.bad` để deploy bỏ qua nó):

```bash
systemctl --user disable --now tradingagents-deploy.timer
cd ~/TradingAgents
git checkout <sha-truoc>
.venv/bin/pip install -e .
systemctl --user restart tradingagents-telegram tradingagents-ui
```

Commit hỏng được ghi vào `deploy.bad` để không thử lại. Muốn thử lại một commit, xoá dòng SHA của nó khỏi
`deploy.bad`.

## Đổi đường dẫn

Nếu repo không ở `~/TradingAgents`, sửa mọi `%h/TradingAgents` trong các file `.service` (đã chép vào
`~/.config/systemd/user/`) thành đường dẫn mới, ví dụ:

```bash
sed -i 's#%h/TradingAgents#%h/code/TradingAgents#g' ~/.config/systemd/user/tradingagents-*.service
systemctl --user daemon-reload
```
