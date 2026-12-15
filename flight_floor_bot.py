import json
import os
from pathlib import Path
import urllib.parse
import urllib.request
from fast_flights import FlightData, Passengers, get_flights

STATE_FILE = Path("last_prices.json")

# Editá acá tus rutas, fechas y pisos máximos en ARS
WATCHLIST = [
    {
        "id": "mdz_scl_18ene_1way",
        "origin": "MDZ",
        "destination": "SCL",
        "date": "2027-01-18",
        "return_date": None,  # None = solo ida
        "max_price_ars": 145000,
    },
    {
        "id": "mdz_brc_18_25ene_rt",
        "origin": "MDZ",
        "destination": "BRC",
        "date": "2027-01-18",
        "return_date": "2027-01-25",  # Ida y vuelta
        "max_price_ars": 120000,
    },
    {
        "id": "mdz_sla_12_18ene_rt",
        "origin": "MDZ",
        "destination": "SLA",
        "date": "2027-01-12",
        "return_date": "2027-01-18",
        "max_price_ars": 120000,
    },
]


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def parse_price_ars(raw_price: str) -> int | None:
    digits = "".join(ch for ch in str(raw_price) if ch.isdigit())
    return int(digits) if digits else None


def check_lowest_flight(item: dict) -> tuple[int | None, str]:
    flight_data = [
        FlightData(
            date=item["date"],
            from_airport=item["origin"],
            to_airport=item["destination"],
        )
    ]
    trip_type = "one-way"

    if item.get("return_date"):
        trip_type = "round-trip"
        flight_data.append(
            FlightData(
                date=item["return_date"],
                from_airport=item["destination"],
                to_airport=item["origin"],
            )
        )

    result = get_flights(
        flight_data=flight_data,
        trip=trip_type,
        seat="economy",
        passengers=Passengers(adults=1),
        fetch_mode="fallback",
    )

    best_price = None
    best_airline = "Desconocida"

    for flight in result.flights:
        # Filtramos vuelos directos (0 escalas)
        if getattr(flight, "stops", 0) != 0:
            continue
        price = parse_price_ars(getattr(flight, "price", ""))
        if price and (best_price is None or price < best_price):
            best_price = price
            best_airline = getattr(flight, "name", "Aerolínea")

    return best_price, best_airline


def send_telegram_message(text: str) -> None:
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Faltan TELEGRAM_TOKEN o TELEGRAM_CHAT_ID.")

    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")

    req = urllib.request.Request(api_url, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        if resp.status != 200:
            raise RuntimeError(f"Error Telegram HTTP {resp.status}")


def main() -> None:
    state = load_state()
    alerts = []

    for item in WATCHLIST:
        try:
            price, airline = check_lowest_flight(item)
        except Exception as err:
            print(f"Error consultando {item['id']}: {err}")
            continue

        target = item["max_price_ars"]
        prev_price = state.get(item["id"])
        tramo = (
            f"{item['date']} al {item['return_date']} (ida y vuelta)"
            if item.get("return_date")
            else f"{item['date']} (solo ida)"
        )

        print(f"[{item['id']}] Menor directo: {price} ARS | Objetivo: {target} ARS")

        if price is not None and price <= target:
            if prev_price is None or price < prev_price:
                alerts.append(
                    f"✈️ <b>Piso encontrado: {item['origin']} → {item['destination']}</b>\n"
                    f"📅 {tramo}\n"
                    f"🏢 Aerolínea: {airline}\n"
                    f"💰 Precio: <b>${price:,.0f} ARS</b> (piso fijado: ${target:,.0f} ARS)"
                )
                state[item["id"]] = price

    if alerts:
        send_telegram_message("\n\n".join(alerts))
        save_state(state)
        print(f"Enviadas {len(alerts)} alerta(s).")
    else:
        print("Sin precios nuevos por debajo del objetivo.")


if __name__ == "__main__":
    main()
