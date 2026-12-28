#!/bin/bash
export LC_ALL=C
# Mini benchmark: ./bench.sh <rotulo>  -> acrescenta uma linha em bench.csv
cd "$(dirname "$0")"; L=${1:-teste}; F=bench.csv
[ -f "$F" ] || echo "rotulo,mem_xfce_pss_mb,mem_mintpane_pss_mb,mem_total_usada_mb,cpu_desktop_pct,abrir_thunar_ms,abrir_config_ms,mem_disponivel_mb,load1" > "$F"
UID_ATUAL="$(id -u)"
somar_pss() {
    local pids="$1" total=0 v
    for p in $pids; do
        v=$(awk '/^(Pss|SwapPss):/{s+=$2}END{print s}' "/proc/$p/smaps_rollup" 2>/dev/null || true)
        total=$((total + ${v:-0}))
    done
    echo $((total / 1024))
}
P_XFCE=$(pgrep -u "$UID_ATUAL" -x 'panel-[0-9]+.*|xfwm4|xfdesktop|xfce4-panel|xfsettingsd|xfce4-notifyd|wrapper-2.0|xfce4-session|picom|plank' || true)
P_XFCE=$(echo "$P_XFCE" | tr ' ' '\n' | sort -un | grep -v "^$$\$" || true)
P_MP=$(pgrep -u "$UID_ATUAL" -f 'win11[-_](start|explorer|captura|tarefas|settings|power-menu|emoji)' || true)
P_MP=$(echo "$P_MP" | tr ' ' '\n' | sort -un | grep -v "^$$\$" || true)
P_ALL=$(printf '%s\n%s\n' "$P_XFCE" "$P_MP" | sort -un | sed '/^$/d')
pss_xfce=$(somar_pss "$P_XFCE")
pss_mp=$(somar_pss "$P_MP")
snap(){ for p in $P_ALL; do [ -r "/proc/$p/stat" ] && echo "$p $(sed 's/.*) //' "/proc/$p/stat" | awk '{print $12+$13}')"; done | sort; }
a=$(snap); sleep 10; b=$(snap)
# so conta processos vivos nas duas leituras; 100 ticks/s => ticks/10s = %
cpu=$(join <(echo "$a") <(echo "$b") | awk '{s+=$3-$2} END{printf "%.1f",s/10}')
lst(){ wmctrl -l | grep -E "$1" | awk '{print $1}' | sort; }
ab(){ # ab <regex do titulo> cmd...: so mede e fecha janela nova COM esse titulo; mediana de 3
 local re=$1; shift
 for i in 1 2 3; do o=$(lst "$re"); s=$(date +%s%3N); "$@" >/dev/null 2>&1 & n=
  for k in $(seq 200); do n=$(comm -13 <(echo "$o") <(lst "$re") | head -1); [ -n "$n" ] && break; sleep .05; done
  e=$(date +%s%3N); [ -n "$n" ] && { echo $((e-s)); wmctrl -ic "$n"; } || echo 99999; sleep 1; done | sort -n | sed -n 2p; }
th=$(ab "Documentos" thunar "$HOME/Documentos"); cf=$(ab " Configurações$" "$HOME/.local/bin/win11-settings")
mem_usada=$(free -m | awk 'NR==2{print $2-$7}')
mem_disp=$(free -m | awk 'NR==2{print $7}')
echo "$L,$pss_xfce,$pss_mp,$mem_usada,$cpu,$th,$cf,$mem_disp,$(cut -d' ' -f1 /proc/loadavg)" >> "$F"; column -s, -t "$F"
