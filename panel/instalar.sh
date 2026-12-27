#!/bin/bash
# Instala el panel web y la sincronización de mods en el VPS. Ejecutar como root.
set -euo pipefail
cd "$(dirname "$0")"
install -o root -g root -m 755 mc-sync mc-hardreset mc-ctl /usr/local/sbin/
mkdir -p /opt/mcpanel/medallas && install -o root -g root -m 644 app.py index.html gimnasios.json /opt/mcpanel/
install -o root -g root -m 644 medallas/*.png /opt/mcpanel/medallas/
install -o root -g root -m 644 mc-datos.py /usr/local/lib/mc-datos.py
[ -x /opt/mcdatos/venv/bin/python ] || { python3 -m venv /opt/mcdatos/venv && /opt/mcdatos/venv/bin/pip install -q nbtlib; }
mkdir -p /var/lib/mcpanel && chown mcbot:mcbot /var/lib/mcpanel
printf 'mcbot ALL=(root) NOPASSWD: /usr/local/sbin/mc-hardreset, /usr/local/sbin/mc-ctl\n' > /etc/sudoers.d/mcpanel
chmod 440 /etc/sudoers.d/mcpanel && visudo -cf /etc/sudoers.d/mcpanel
touch /var/log/mc-sync.log && chmod 644 /var/log/mc-sync.log
cat > /etc/systemd/system/mcpanel.service <<'U'
[Unit]
Description=Panel web COBBLEVERSE
After=network-online.target
[Service]
User=mcbot
WorkingDirectory=/opt/mcpanel
ExecStart=/opt/mcbot/venv/bin/python app.py
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
U
# Mods: se sincronizan 2 minutos antes del reinicio diario del panel AMP (misma hora del sistema)
echo '58 7 * * * root /usr/local/sbin/mc-sync' > /etc/cron.d/mc-sync
# nginx: /estado/ -> panel
CONF=$(grep -rl "proxy_pass" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | head -1)
if ! grep -q "location /estado/" "$CONF"; then
  cp "$CONF" /root/nginx-respaldo.conf
  python3 - "$CONF" <<'P'
import sys,re
p=sys.argv[1]; s=open(p).read()
blk="    location /estado/ {\n        proxy_pass http://127.0.0.1:8090/;\n        proxy_set_header X-Real-IP $remote_addr;\n    }\n\n"
i=s.find("location /")
s=s[:i]+blk.lstrip()+"    "+s[i:] if i>=0 else s
open(p,"w").write(s)
P
  nginx -t || { cp /root/nginx-respaldo.conf "$CONF"; echo "nginx revertido"; exit 1; }
  systemctl reload nginx
fi
systemctl daemon-reload && systemctl enable --now mcpanel && systemctl restart mcpanel
echo "INSTALADO-PANEL-OK  conf=$CONF  hora-sistema=$(date '+%H:%M %Z')"
