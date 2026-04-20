#!/usr/bin/env python3
"""
ARBITRAJE BOT - Alertas de Surebets
===================================
Monitorea casas de apuestas y detecta oportunidades de arbitraje.
Alerta por Telegram cuando encuentra surebets.
"""

import os
import json
import time
import requests
import argparse
from datetime import datetime
from threading import Thread
from http.server import HTTPServer, BaseHTTPRequestHandler

# =============================================================================
# CONFIGURACIÓN
# =============================================================================
CONFIG_FILE = "arbitraje_config.json"

DEFAULT_CONFIG = {
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "theodds_api_key": "",
    "sports": ["soccer_epl", "soccer_laliga", "basketball_nba", "tennis_atp"],
    "regions": ["eu", "us", "uk"],
    "min_surebet_profit": 1.0,  # % mínimo de profit
    "check_interval": 60,  # segundos entre checks
    "enabled": True
}

# Casas de apuestas soportadas por The-Odds-API
BOOKMAKERS = {
    "draftkings": "DraftKings",
    "fanduel": "FanDuel",
    "betmgm": "BetMGM",
    "bet365": "Bet365",
    "williamhill": "William Hill",
    "ladbrokes": "Ladbrokes",
    "paddypower": "Paddy Power",
    "unibet": "Unibet",
    "betfair": "Betfair",
    "bwin": "Bwin",
    "betway": "Betway",
    "dafabet": "Dafabet",
    "pinnacle": "Pinnacle",
    "marathonbet": "Marathonbet",
    "bovada": "Bovada",
    "pointsbetus": "PointsBet US",
    "bars": "BAR",
    "betcris": "BetCris",
    "betonline": "BetOnline",
    "heritage": "Heritage Sports",
    "intertops": "Intertops",
    "betvictor": "BetVictor",
    "boylesports": "Boylesports",
    "coral": "Coral",
    "skybet": "Sky Bet",
    "titanbet": "TitanBet",
    "winner": "Winner",
    "m bet": "MBet",
    "jetbull": "JetBull",
    "ps3838": "PS3838",
    "golf": "GGBet",
    "lunabet": "LunaBet",
    "mybookie": "MyBookie",
    "busr": "Busr",
    "twinspires": "Twinspires",
    "barstoolsports": "Barstool Sports",
    "betrivers": "BetRivers",
    "wynnbet": "WynnBET",
    "unibet": "Unibet",
    "bwin": "Bwin",
    "bwin": "Bwin",
    "bwin": "Bwin",
}

config = DEFAULT_CONFIG.copy()

# =============================================================================
# UTILIDADES
# =============================================================================
class PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
    def log_message(self, *args):
        pass

def start_ping_server():
    port = int(os.environ.get("PORT", 8080))
    HTTPServer(("0.0.0.0", port), PingHandler).serve_forever()

def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

# =============================================================================
# CONFIGURACIÓN
# =============================================================================
def load_config():
    global config
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                loaded = json.load(f)
                config.update(loaded)
                log(f"✅ Config cargada: {CONFIG_FILE}")
        except Exception as e:
            log(f"⚠️ Error cargando config: {e}")

def save_config():
    global config
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(config, f, indent=2)
        log(f"✅ Config guardada: {CONFIG_FILE}")
    except Exception as e:
        log(f"⚠️ Error guardando config: {e}")

def apply_config():
    global config

# =============================================================================
# THE ODDS API
# =============================================================================
THE_ODDS_API_BASE = "https://api.the-odds-api.com/v4"

def get_odds(sport, region="eu"):
    """Obtiene odds de The-Odds-API"""
    if not config["theodds_api_key"]:
        log("❌ API key de The-Odds-API no configurada")
        return []
    
    url = f"{THE_ODDS_API_BASE}/sports/{sport}/odds"
    params = {
        "apiKey": config["theodds_api_key"],
        "regions": region,
        "oddsFormat": "decimal"
    }
    
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code == 200:
            return r.json()
        elif r.status_code == 401:
            log("❌ API key inválida")
            return []
        else:
            log(f"⚠️ Error API: {r.status_code}")
            return []
    except Exception as e:
        log(f"⚠️ Error request: {e}")
        return []

def get_available_sports():
    """Lista deportes disponibles"""
    if not config["theodds_api_key"]:
        return []
    
    try:
        url = f"{THE_ODDS_API_BASE}/sports"
        params = {"apiKey": config["theodds_api_key"]}
        r = requests.get(url, params=params, timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        log(f"⚠️ Error sports: {e}")
        return []

# =============================================================================
# DETECCIÓN DE ARBITRAJE
# =============================================================================
def calculate_arbitrage(home_odds, draw_odds, away_odds):
    """
    Calcula arbitraje para 3-way (1X2)
    Retorna: (profit%, mejor combinación de casas)
    """
    if not all([home_odds, draw_odds, away_odds]):
        return None, None
    
    # Probabilidades implícitas
    prob_home = 1 / home_odds
    prob_draw = 1 / draw_odds
    prob_away = 1 / away_odds
    total_prob = prob_home + prob_draw + prob_away
    
    # Si total < 1 hay arbitraje
    if total_prob < 1:
        profit_pct = (1 - total_prob) * 100
        return profit_pct, {
            "home": home_odds,
            "draw": draw_odds,
            "away": away_odds
        }
    
    return None, None

def find_surebets(events):
    """
    Analiza eventos y busca surebets.
    Retorna lista de oportunidades encontradas.
    """
    surebets = []
    min_profit = config["min_surebet_profit"]
    
    for event in events:
        bookmakers = event.get("bookmakers", [])
        if len(bookmakers) < 2:
            continue
        
        # Extraer cuotas por resultado
        home_odds = {}
        draw_odds = {}
        away_odds = {}
        
        for bm in bookmakers:
            bm_name = bm.get("title", "unknown").lower()
            
            for market in bm.get("markets", []):
                if market.get("key") == "h2h":  # 1X2
                    outcomes = market.get("outcomes", [])
                    for outcome in outcomes:
                        name = outcome.get("name")
                        price = outcome.get("price")
                        
                        if name == event.get("home_team"):
                            home_odds[bm_name] = price
                        elif name == event.get("away_team"):
                            away_odds[bm_name] = price
                        elif name == "Draw":
                            draw_odds[bm_name] = price
        
        # Buscar mejor combinación entre casas
        if home_odds and draw_odds and away_odds:
            # Combinar mejores odds de cada casa
            best_home = max(home_odds.values()) if home_odds else 0
            best_draw = max(draw_odds.values()) if draw_odds else 0
            best_away = max(away_odds.values()) if away_odds else 0
            
            profit, combo = calculate_arbitrage(best_home, best_draw, best_away)
            
            if profit and profit >= min_profit:
                # Encontrar qué casa ofrece cada cuota
                home_bm = max(home_odds, key=home_odds.get) if home_odds else "N/A"
                draw_bm = max(draw_odds, key=draw_odds.get) if draw_odds else "N/A"
                away_bm = max(away_odds, key=away_odds.get) if away_odds else "N/A"
                
                surebets.append({
                    "event": f"{event.get('home_team')} vs {event.get('away_team')}",
                    "sport": event.get("sport_key"),
                    "profit": profit,
                    "home": {"odds": best_home, "bookmaker": home_bm},
                    "draw": {"odds": best_draw, "bookmaker": draw_bm},
                    "away": {"odds": best_away, "bookmaker": away_bm},
                    "commence": event.get("commence_time"),
                })
    
    return surebets

def find_2way_surebets(events):
    """Busca arbitraje en mercados 2-way (over/under, etc)"""
    surebets = []
    min_profit = config["min_surebet_profit"]
    
    for event in events:
        bookmakers = event.get("bookmakers", [])
        if len(bookmakers) < 2:
            continue
        
        for market_type in ["totals", "spread"]:
            over_odds = {}
            under_odds = {}
            
            for bm in bookmakers:
                bm_name = bm.get("title", "unknown").lower()
                
                for market in bm.get("markets", []):
                    if market.get("key") == market_type:
                        outcomes = market.get("outcomes", [])
                        for outcome in outcomes:
                            name = outcome.get("name")
                            price = outcome.get("price")
                            
                            if "over" in name.lower():
                                over_odds[bm_name] = price
                            elif "under" in name.lower():
                                under_odds[bm_name] = price
            
            if over_odds and under_odds:
                best_over = max(over_odds.values())
                best_under = max(under_odds.values())
                
                total_prob = (1/best_over) + (1/best_under)
                
                if total_prob < 1:
                    profit = (1 - total_prob) * 100
                    if profit >= min_profit:
                        surebets.append({
                            "event": f"{event.get('home_team')} vs {event.get('away_team')}",
                            "sport": event.get("sport_key"),
                            "type": market_type,
                            "profit": profit,
                            "over": {"odds": best_over, "bookmaker": max(over_odds, key=over_odds.get)},
                            "under": {"odds": best_under, "bookmaker": max(under_odds, key=under_odds.get)},
                            "commence": event.get("commence_time"),
                        })
    
    return surebets

# =============================================================================
# TELEGRAM
# =============================================================================
def send_telegram(message):
    """Envía mensaje a Telegram"""
    if not config["telegram_bot_token"] or not config["telegram_chat_id"]:
        log("⚠️ Telegram no configurado")
        return False
    
    url = f"https://api.telegram.org/bot{config['telegram_bot_token']}/sendMessage"
    data = {
        "chat_id": config["telegram_chat_id"],
        "text": message,
        "parse_mode": "HTML"
    }
    
    try:
        r = requests.post(url, json=data, timeout=10)
        if r.status_code == 200:
            log("✅ Alerta enviada")
            return True
        else:
            log(f"⚠️ Error Telegram: {r.status_code}")
            return False
    except Exception as e:
        log(f"⚠️ Error Telegram: {e}")
        return False

def format_surebet_alert(sb):
    """Formatea una oportunidad de arbitraje para Telegram"""
    msg = "🔔 <b>ARBITRAJE DETECTADO</b>\n\n"
    msg += f"🏆 {sb.get('event', 'N/A')}\n"
    msg += f"📊 Tipo: {sb.get('type', '1X2')}\n"
    msg += f"💰 <b>Profit: {sb['profit']:.2f}%</b>\n\n"
    
    if "home" in sb:
        msg += "📈 <b>1X2:</b>\n"
        msg += f"  🏠 {sb['home']['bookmaker']}: {sb['home']['odds']}\n"
        if "draw" in sb:
            msg += f"  ➖ {sb['draw']['bookmaker']}: {sb['draw']['odds']}\n"
        msg += f"  ✈️ {sb['away']['bookmaker']}: {sb['away']['odds']}\n"
    else:
        msg += f"  Over: {sb['over']['bookmaker']} @ {sb['over']['odds']}\n"
        msg += f"  Under: {sb['under']['bookmaker']} @ {sb['under']['odds']}\n"
    
    msg += f"\n⏰ Starts: {sb.get('commence', 'N/A')[:19]}"
    msg += "\n\n<i>Apuesta responsable 🐕</i>"
    
    return msg

# =============================================================================
# MONITOREO
# =============================================================================
def check_arbitrage():
    """Ejecuta un ciclo de verificación"""
    log("🔍 Verificando arbitrajes...")
    
    all_surebets = []
    
    for sport in config["sports"]:
        for region in config["regions"]:
            events = get_odds(sport, region)
            
            if not events:
                continue
            
            log(f"  📊 {sport}/{region}: {len(events)} eventos")
            
            # 1X2
            surebets_3way = find_surebets(events)
            all_surebets.extend(surebets_3way)
            
            # 2-way
            surebets_2way = find_2way_surebets(events)
            all_surebets.extend(surebets_2way)
    
    # Enviar alertas
    for sb in all_surebets:
        msg = format_surebet_alert(sb)
        send_telegram(msg)
    
    if all_surebets:
        log(f"✅ {len(all_surebets)} oportunidades encontradas")
    else:
        log("ℹ️ Sin arbitrajes disponibles")
    
    return all_surebets

def monitoring_loop():
    """Loop principal de monitoreo"""
    interval = config["check_interval"]
    log(f"🟢 Monitoreo iniciado (cada {interval}s)")
    
    while config["enabled"]:
        try:
            check_arbitrage()
        except Exception as e:
            log(f"⚠️ Error en ciclo: {e}")
        
        time.sleep(interval)

# =============================================================================
# MENÚ INTERACTIVO
# =============================================================================
def configure_telegram():
    print("\n" + "="*50)
    print("📱 CONFIGURAR TELEGRAM")
    print("="*50)
    config["telegram_bot_token"] = input("Bot Token: ").strip()
    config["telegram_chat_id"] = input("Chat ID: ").strip()
    save_config()
    print("✅ Guardado!")

def configure_api():
    print("\n" + "="*50)
    print("🔑 CONFIGURAR THE-ODDS-API")
    print("="*50)
    print("Obtén tu API key gratis en: https://the-odds-api.com")
    config["theodds_api_key"] = input("API Key: ").strip()
    save_config()
    
    # Test
    sports = get_available_sports()
    if sports:
        print(f"✅ Conexión OK! {len(sports)} deportes disponibles")
    else:
        print("❌ Error de conexión")

def configure_params():
    print("\n" + "="*50)
    print("⚙️ CONFIGURAR PARÁMETROS")
    print("="*50)
    
    print(f"\nDeportes actuales: {config['sports']}")
    new_sports = input("Nuevos deportes (separados por coma): ").strip()
    if new_sports:
        config["sports"] = [s.strip() for s in new_sports.split(",")]
    
    print(f"\nRegiones actuales: {config['regions']}")
    new_regions = input("Nuevas regiones (eu,us,uk): ").strip()
    if new_regions:
        config["regions"] = [r.strip() for r in new_regions.split(",")]
    
    print(f"\nProfit mínimo actual: {config['min_surebet_profit']}%")
    new_min = input("Nuevo profit mínimo %: ").strip()
    if new_min:
        config["min_surebet_profit"] = float(new_min)
    
    print(f"\nIntervalo actual: {config['check_interval']}s")
    new_interval = input("Nuevo intervalo (segundos): ").strip()
    if new_interval:
        config["check_interval"] = int(new_interval)
    
    save_config()
    print("✅ Guardado!")

def show_status():
    print("\n" + "="*50)
    print("📊 ESTADO ACTUAL")
    print("="*50)
    print(f"Telegram: {'✅' if config['telegram_bot_token'] else '❌'}")
    print(f"API Key:   {'✅' if config['theodds_api_key'] else '❌'}")
    print(f"Deportes:  {config['sports']}")
    print(f"Regiones:  {config['regions']}")
    print(f"Profit ≥:  {config['min_surebet_profit']}%")
    print(f"Intervalo: {config['check_interval']}s")
    print("="*50)

def test_alert():
    msg = "🧪 <b>Test de Alerta</b>\n\nBot arbitraje funcionando! ✅"
    send_telegram(msg)

def main_menu():
    load_config()
    apply_config()
    
    while True:
        print("\n" + "="*50)
        print("🎰 ARBITRAJE BOT - ALERTAS")
        print("="*50)
        print("1. ▶️  Iniciar monitoreo")
        print("2. 🔍 Verificar ahora (una vez)")
        print("3. 📱 Configurar Telegram")
        print("4. 🔑 Configurar The-Odds-API")
        print("5. ⚙️ Configurar parámetros")
        print("6. 📊 Ver estado")
        print("7. 🧪 Probar alerta")
        print("0. ❌ Salir")
        print("="*50)
        
        choice = input("Opción: ").strip()
        
        if choice == "1":
            if not config["theodds_api_key"]:
                print("❌ Configura la API primero (opción 4)")
                continue
            monitoring_loop()
            
        elif choice == "2":
            if not config["theodds_api_key"]:
                print("❌ Configura la API primero (opción 4)")
                continue
            check_arbitrage()
            
        elif choice == "3":
            configure_telegram()
            
        elif choice == "4":
            configure_api()
            
        elif choice == "5":
            configure_params()
            
        elif choice == "6":
            show_status()
            
        elif choice == "7":
            test_alert()
            
        elif choice == "0":
            config["enabled"] = False
            print("👋 Hasta luego!")
            break
        else:
            print("❌ Opción inválida")

# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    # Ping server en background
    Thread(target=start_ping_server, daemon=True).start()
    
    parser = argparse.ArgumentParser(description="Arbitraje Bot - Alertas de Surebets")
    parser.add_argument("--check-once", action="store_true", help="Verificar una vez y salir")
    parser.add_argument("--sport", help="Deporte específico")
    parser.add_argument("--region", default="eu", help="Región (eu, us, uk)")
    parser.add_argument("--telegram", action="store_true", help="Enviar resultado por Telegram")
    
    args = parser.parse_args()
    
    load_config()
    apply_config()
    
    if args.check_once:
        log("🔍 Modo verificación única")
        check_arbitrage()
    else:
        main_menu()