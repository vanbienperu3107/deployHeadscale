# CLIProxyAPI trên vpn4

Biến subscription **Claude Code** và **OpenAI Codex** đã đăng nhập sẵn trên server
thành API tương thích OpenAI / Anthropic / Gemini, để mọi ứng dụng khác (WhatsApp
agent, wikiAgent, script…) gọi được mà không cần API key trả tiền riêng.

- Upstream: [router-for-me/CLIProxyAPI](https://github.com/router-for-me/CLIProxyAPI)
- Host: **vpn4** (`149.104.66.174` / `vpn4.hangocthanh.io.vn`)
- Endpoint: `http://<vpn4>:28417` — **công khai**, xác thực bằng API key
- Deploy: workflow [`deploy-cliproxy.yml`](../.github/workflows/deploy-cliproxy.yml) (`workflow_dispatch`)

## 1. Vì sao cổng 28417 mà không phải 443 hay 8317

Trên vpn4, `derper` đã chiếm 80/443/3478 (Let's Encrypt autocert của
`vpn4.hangocthanh.io.vn`) nên không dùng được 443.

Cổng ngoài cũng **không** dùng 8317 mặc định của CLIProxyAPI: bot quét Internet đi
theo danh sách cổng mặc định, đổi sang cổng lạ là cắt gần hết lưu lượng dò tìm.
Chọn `28417` vì nó nằm **dưới** dải ephemeral của vpn4 (`32768–60999`) nên không
đụng cổng nguồn của kết nối đi ra. Bên trong container vẫn là 8317 (`config.yaml`
giữ nguyên) — chỉ ánh xạ `28417 -> 8317` thay đổi.

| Cổng host | Bind | Dùng để |
|---|---|---|
| `28417` | `0.0.0.0` | API chính (→ 8317 trong container), ai cũng gọi được → **bắt buộc** có `api-keys` |
| `54545` | `127.0.0.1` | Callback OAuth Claude Code (chỉ dùng lúc đăng nhập) |
| `1455` | `127.0.0.1` | Callback OAuth OpenAI Codex |
| `8085` | `127.0.0.1` | Callback OAuth Gemini CLI (dự phòng) |

> ⚠️ Đây là **HTTP trần** — API key đi trong header không mã hoá, và đổi cổng chỉ
> làm giảm bị quét chứ không phải bảo mật. Muốn siết thật thì xem mục
> [6. Siết bảo mật](#6-siết-bảo-mật).

> Đổi cổng thì phải đổi ở cả 3 chỗ: `docker-compose.yml`, `deploy-cliproxy.yml` và
> `test/cliproxy_integration.sh` — [test](../test/test_cliproxy_config.py) bắt lệch.

## 2. Cấu trúc thư mục (trên vpn4: `/opt/deployHeadscale/cliproxy`)

```
cliproxy/
├── docker-compose.yml       # commit — stack thật
├── config.template.yaml     # commit — template, chứa placeholder
├── config.yaml              # KHÔNG commit — workflow sinh ra từ template + secrets
├── auths/                   # KHÔNG commit — token OAuth Claude/Codex (bind mount)
└── logs/                    # KHÔNG commit
```

**`auths/` là thứ quý nhất**: mất nó = phải đăng nhập lại toàn bộ. Nó là bind mount
nên deploy lại (`git reset --hard` + `compose up`) không đụng tới. Workflow deploy
cố tình **không** có `git clean` hay `docker compose down -v`
([test](../test/test_cliproxy_config.py) chặn việc đó tái xuất hiện).

## 3. Deploy

Secrets cần có trong repo:

| Secret | Ý nghĩa |
|---|---|
| `CLIPROXY_API_KEY` | Key client phải gửi kèm khi gọi 28417 |
| `CLIPROXY_MGMT_KEY` | Key của Management API (`/v0/management`) và mật khẩu đăng nhập trang quản trị `/management.html` |
| `SSH_HOST_VPN4`, `SSH_USER`, `SSH_KEY`, `SSH_PORT`, `DEPLOY_PATH` | đã có sẵn, dùng chung với các stack vpn4 khác |

```bash
gh workflow run deploy-cliproxy.yml --ref main
# nâng version image:
gh workflow run deploy-cliproxy.yml --ref main -f image_tag=v7.2.112
```

Workflow sẽ: cập nhật repo trên vpn4 → sinh `config.yaml` (chmod 600) → `docker compose pull/up`
→ verify **có key = 200 / không key = 401** từ cả trong host lẫn từ Internet.

### 3b. Kho Postgres cho config + token (PGSTORE, từ 2026-10-02)

Bật thì key thêm qua `/management.html` (Gemini, OpenAI, api-keys…) và token OAuth
nằm trong Postgres vpn6 (DB `derp`, schema riêng `cliproxy_store`) — **sống qua mọi
lần deploy**. Không có secret thì stack chạy bằng file như cũ.

| Bước | Lệnh |
|---|---|
| 1. Secret | `openssl rand -hex 24 \| gh secret set CLIPROXY_STORE_PG_PASSWORD` (chỉ `[A-Za-z0-9]`, ≥ 24) |
| 2. Role + schema | `gh workflow run migrate-cliproxy-store.yml` (chạy lại khi xoay mật khẩu) |
| 3. Bật | `gh workflow run deploy-cliproxy.yml --ref main` |
| Tắt | Xoá secret `CLIPROXY_STORE_PG_PASSWORD` rồi deploy: config + token mới nhất được kéo về `config.yaml` + `auths/` |

Quy tắc khi đang bật:

- **Chỉ seed lần đầu.** DB trống → nạp `config.yaml` đang chạy + `auths/*.json`
  (backup trước vào `backups/`). DB có dữ liệu → deploy **không ghi đè** gì.
- **Khoá cũ luôn dùng được.** Mỗi deploy gom mọi khoá API đang hiệu lực (config cũ,
  spool DB, file dùng chung OpenCode, secret), **chỉ thêm** khoá thiếu qua Management
  API rồi gọi `/v1/models` bằng **từng khoá**. Một khoá 401 = deploy đỏ; nếu vừa bật
  PGSTORE thì tự rollback về file. Không bao giờ xoá khoá nào.
- **Sửa token/config bằng file trên vpn4 không còn tác dụng** — dùng web hoặc
  Management API. `configure-cliproxy-quota-failover.yml` đã chuyển sang API.
- **Bảo mật:** `auth_store` chứa refresh token, `config_store` chứa provider key.
  Backup DB `derp` phải giữ như mật khẩu.

Vận hành tay (trên vpn4, thư mục `cliproxy/`):

```bash
bash pgstore.sh export     # spool DB -> config.yaml + auths/ (để rollback tay)
sudo docker logs cliproxy 2>&1 | grep postgres-backed   # đang dùng DB?
```

## 4. Đăng nhập Claude và Codex (làm 1 lần, sau đó token tự refresh)

Server không có trình duyệt, còn OAuth của Claude/Codex bắt buộc redirect về
`localhost` — nên phải **đưa cổng callback về máy có trình duyệt bằng SSH tunnel**.

**Bước 1 — mở tunnel** (chạy trên máy cá nhân, giữ cửa sổ này mở):

```bash
ssh -N -L 54545:127.0.0.1:54545 -L 1455:127.0.0.1:1455 <user>@149.104.66.174
```

**Bước 2 — chạy lệnh login trong container** (SSH cửa sổ khác vào vpn4):

```bash
# Claude Code (callback 54545)
docker exec -it cliproxy ./CLIProxyAPI -claude-login -no-browser

# OpenAI Codex (callback 1455)
docker exec -it cliproxy ./CLIProxyAPI -codex-login -no-browser
```

Lệnh in ra một URL → mở URL đó bằng trình duyệt **trên máy đang mở tunnel** →
đăng nhập/authorize → trình duyệt nhảy về `localhost:54545` (hoặc `1455`) → tunnel
đẩy ngược vào container → token được ghi vào `auths/`.

Codex còn có đường không cần tunnel (device code, nhập mã trên máy khác):

```bash
docker exec -it cliproxy ./CLIProxyAPI -codex-device-login
```

**Bước 3 — kiểm tra:**

```bash
ls -1 /opt/deployHeadscale/cliproxy/auths          # phải thấy claude-*.json, codex-*.json
curl -s -H "Authorization: Bearer $CLIPROXY_API_KEY" http://127.0.0.1:28417/v1/models
```

Sau khi có token, `/v1/models` phải liệt kê model Claude + GPT.

## 5. Cách gọi

```bash
# OpenAI-compatible
curl http://149.104.66.174:28417/v1/chat/completions \
  -H "Authorization: Bearer $CLIPROXY_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"claude-opus-5","messages":[{"role":"user","content":"ping"}]}'

# Anthropic-compatible
curl http://149.104.66.174:28417/v1/messages \
  -H "x-api-key: $CLIPROXY_API_KEY" -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{"model":"claude-opus-5","max_tokens":64,"messages":[{"role":"user","content":"ping"}]}'
```

Trỏ công cụ sẵn có vào proxy:

```bash
# Claude Code
export ANTHROPIC_BASE_URL=http://149.104.66.174:28417
export ANTHROPIC_AUTH_TOKEN=$CLIPROXY_API_KEY

# SDK OpenAI / thư viện bất kỳ
export OPENAI_BASE_URL=http://149.104.66.174:28417/v1
export OPENAI_API_KEY=$CLIPROXY_API_KEY
```

`GET /v1/models` là cách nhanh nhất để biết account nào đang sống.

## 6. Siết bảo mật

Theo thứ tự đáng làm:

1. **Đổi key**: sửa secret `CLIPROXY_API_KEY` rồi chạy lại workflow. Key cũ chết ngay.
2. **Giới hạn IP nguồn** (không cần TLS, hiệu quả nhất nếu chỉ vài máy gọi):
   ```bash
   iptables -I DOCKER-USER -p tcp --dport 8317 ! -s <IP-được-phép> -j DROP
   # 8317 ở đây là cổng ĐÍCH bên trong container (DOCKER-USER soi sau khi DNAT),
   # không phải 28417 — kiểm bằng: iptables -L DOCKER-USER -n -v
   ```
   Nhớ ghi vào runbook vì rule iptables không nằm trong repo.
3. **Bật TLS**: đặt cert/key vào `cliproxy/` rồi sửa `tls.enable: true` trong
   `config.template.yaml`. Không dùng chung cert của derper được vì derper giữ
   autocert cache riêng và tự gia hạn.
4. **Management API chỉ nhận loopback** (từ 2026-12-12, trước đó `allow-remote: true`
   từ 2026-09-10): `allow-remote: false`, gọi từ 443, 28417 hay tailnet đều nhận 403,
   trang `/management.html` vẫn tải được nhưng không đăng nhập được. Gọi từ host vpn4 bằng
   cách vào network namespace của container:
   `sudo nsenter --net=/proc/$(docker inspect -f '{{.State.Pid}}' cliproxy)/ns/net curl -H "Authorization: Bearer <key>" http://127.0.0.1:8317/v0/management/config`.
   Deploy dùng cách này trong `pgstore.sh` (`mgmt_keys`). Plugin `cliproxy-models` của
   OpenCode2 và các workflow `verify-cliproxy-v8`, `verify-credential-round-robin`,
   `configure-cliproxy-quota-failover` gọi management từ xa nên sẽ nhận 403.
   Muốn mở lại: đặt `allow-remote: true` trong template, sửa test
   `test_management_chi_nhan_loopback`, rồi deploy.
5. **Reset cooldown hằng ngày** chạy trên vpn4, không còn trên GitHub
   (`cliproxy/reset-cooldowns/`): timer `cliproxy-reset-cooldowns.timer` 03:00 UTC →
   `/usr/local/sbin/cliproxy-reset-cooldowns` (nsenter) → `reset.py` (đồng bộ plugin
   model-fallback-router, `reset-quota` từng credential claude/codex). Key ở
   `/etc/cliproxy-reset/mgmt.key` (root 600). Cài:
   ```bash
   install -d -m 700 /etc/cliproxy-reset /usr/local/lib/cliproxy-reset
   install -m 700 reset.py /usr/local/lib/cliproxy-reset/reset.py
   install -m 700 cliproxy-reset-cooldowns /usr/local/sbin/
   install -m 644 cliproxy-reset-cooldowns.service cliproxy-reset-cooldowns.timer /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now cliproxy-reset-cooldowns.timer
   /usr/local/sbin/cliproxy-reset-cooldowns --dry-run   # chỉ GET
   ```

## 7. Vận hành

```bash
cd /opt/deployHeadscale/cliproxy
docker compose ps                    # trạng thái + healthcheck
docker compose logs --tail 100 -f    # log
docker compose restart               # restart nhanh
ls -1 auths/                          # các account đang có
```

- **Gỡ 1 account**: xoá file `auths/<provider>-*.json` rồi `docker compose restart`.
- **Backup**: `tar czf cliproxy-auths-$(date +%F).tgz -C /opt/deployHeadscale/cliproxy auths`
  — file này chứa refresh token, giữ như mật khẩu.
- **Nâng version**: `gh workflow run deploy-cliproxy.yml -f image_tag=vX.Y.Z`. Muốn
  cố định lâu dài thì sửa tag mặc định trong `docker-compose.yml` (CI chặn `:latest`).

## 8. Chuyển sang server khác

Stack không phụ thuộc gì vào vpn4 ngoài việc 80/443 đã bận. Các bước:

1. **Backup token trên server cũ**:
   ```bash
   tar czf /tmp/cliproxy-auths.tgz -C /opt/deployHeadscale/cliproxy auths
   ```
   Copy về máy cá nhân (`scp`). Không có bước này thì phải login lại từ đầu —
   không mất mát gì ngoài thời gian, nhưng phải có trình duyệt + tunnel.
2. **Chuẩn bị server mới**: Docker + Docker Compose, cổng 28417 chưa ai dùng
   (`ss -tlnp | grep 28417`), và cổng đó nằm ngoài dải ephemeral của máy mới
   (`sysctl net.ipv4.ip_local_port_range`), không firewall chặn.
3. **Đổi secret trỏ host**: workflow đang dùng `secrets.SSH_HOST_VPN4`. Nếu sang
   host khác thì sửa `deploy-cliproxy.yml` dùng secret host mới (vd `SSH_HOST_VPN7`)
   và đảm bảo `SSH_USER`/`SSH_KEY`/`DEPLOY_PATH` đúng cho host đó. Đồng thời đổi
   `concurrency.group` nếu host mới không phải vpn4 (group hiện tại là
   `deploy-vpn4-host`, dùng để xếp hàng với derper/vpn-gw).
4. **Deploy**: `gh workflow run deploy-cliproxy.yml --ref main` → stack lên nhưng
   chưa có token.
5. **Phục hồi token**:
   ```bash
   tar xzf cliproxy-auths.tgz -C /opt/deployHeadscale/cliproxy
   chmod 700 /opt/deployHeadscale/cliproxy/auths
   docker compose -f /opt/deployHeadscale/cliproxy/docker-compose.yml restart
   ```
   Token OAuth không gắn với IP server nên bê nguyên sang máy khác vẫn chạy.
6. **Cập nhật client**: mọi nơi đang trỏ `http://149.104.66.174:28417` phải đổi sang
   IP/host mới (`ANTHROPIC_BASE_URL`, `OPENAI_BASE_URL`, biến trong app).
7. **Tắt server cũ** sau khi `GET /v1/models` trên server mới trả 200 kèm đủ model,
   và nhớ xoá `auths/` trên server cũ (`shred -u auths/*.json`) vì nó còn refresh token.

## 9. Sự cố thường gặp

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| `/v1/models` trả 401 dù có key | Key không khớp `config.yaml` trên server. Chạy lại workflow để ghi lại config từ secret. |
| `/v1/models` trả 200 nhưng `data` rỗng | Chưa login account nào, hoặc token hết hạn/bị revoke → xem mục 4, kiểm tra `ls auths/`. |
| Login xong trình duyệt báo "không kết nối được localhost" | Tunnel SSH chưa mở hoặc sai cổng (Claude 54545, Codex 1455). |
| Gọi API bị 429/quota | Subscription hết hạn mức. Thêm account thứ 2 bằng cách login lần nữa — `routing.strategy: round-robin` sẽ tự chia tải. |
| Container `unhealthy` | `docker compose logs --tail 100`; healthcheck chỉ mở TCP tới 8317 **bên trong container** nên unhealthy = tiến trình chết hoặc chưa bind được cổng. |
| Gọi vào `:28417` bị treo/không kết nối | Container chưa recreate sau khi đổi cổng (`docker compose up -d`), hoặc đang gọi nhầm cổng cũ 8317 — cổng đó cố ý không còn publish ra ngoài. |
| Client treo mãi ở "Thinking", server log thấy `200` rồi tiến trình khởi động lại | **Bị OOM-kill giữa request.** Xác nhận bằng `dmesg -T \| tail -30` (tìm `Memory cgroup out of memory`) và `docker inspect cliproxy --format '{{.RestartCount}}'`. Đã xảy ra 2026-08-02 khi `mem_limit: 512m` + ghi request log ra file; đã sửa bằng `mem_limit: 1g` + `commercial-mode: true` + `logging-to-file: false`. |
| vpn4 hết RAM | Stack bị chặn ở `mem_limit: 1g`; theo dõi bằng `docker stats --no-stream cliproxy`. Chạm 100% liên tục = phải giảm tải hoặc nâng RAM — derper + vpn-gw cũng đang chạy trên 2GB. |
| Thư mục `logs/` phình to | Request log cũ (`request-log-parts-*`, mỗi file tới 32MB). Deploy tự dọn; muốn dọn tay: `find logs -maxdepth 1 -name 'request-log-parts-*' -type d -exec rm -rf {} +`. |

## 10. Lưu ý

Proxy này dùng chính subscription cá nhân (Claude Code / Codex) để phục vụ ứng dụng
khác. Tuân theo điều khoản của từng nhà cung cấp là trách nhiệm của người vận hành;
đừng chia sẻ API key ra ngoài phạm vi mình kiểm soát.
