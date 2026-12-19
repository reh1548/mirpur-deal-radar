# SPEC.md — Mirpur Deal Radar (v1)

## 1. Objective
A zero-cost, daily grocery deal aggregator for Pallabi / Mirpur 11, Dhaka.
Every day at 08:00 AM BST (`0 2 * * *` UTC), a GitHub Actions job scrapes active discounts from supported stores, normalizes prices to base units (BDT/kg, BDT/L, BDT/pc), subtracts round-trip transport or delivery costs, updates a static Mobile PWA (`docs/data/deals.json`), and sends ntfy push alerts on Fridays (BST) or manual `workflow_dispatch`.

## 2. Scope & Store Cost Matrix (v1)
Only include stores with reliable web/JSON endpoints. Pandamart/Foodi (aggressive WAF blocking datacenter IPs) are explicitly OUT OF SCOPE for v1.

| Store ID | Display Name | Location / Type | Round-Trip / Delivery Cost (BDT) | Free Delivery Threshold (BDT) |
| :--- | :--- | :--- | :--- | :--- |
| `chaldal` | Chaldal | Online Delivery | 59 | 1500 |
| `shwapno` | Shwapno | Mirpur 10 / 11 (Bata) | 80 (Rickshaw RT) | N/A |
| `meenabazar` | Meena Bazar | Mirpur 10 / 12 | 90 (Rickshaw RT) | N/A |
| `agora` | Agora | ECB Chattar | 100 (Rickshaw RT) | N/A |
| `princebazar` | Prince Bazar | Mirpur Block-B | 70 (Rickshaw RT) | 1450 |
| `dailyshopping` | Daily Shopping | Mirpur 12 Block-B | 70 (Rickshaw RT) | N/A |

## 3. Data Contracts (Pydantic v2)

### `RawProduct` (Adapter Output)
- `store_id: Literal["chaldal", "shwapno", "meenabazar", "agora", "princebazar", "dailyshopping"]`
- `external_id: str`
- `name: str`
- `regular_price: float` (must be > 0)
- `sale_price: float` (must be > 0 and <= `regular_price`)
- `in_stock: bool`
- `url: str`
- `image_url: Optional[str]`
- `scraped_at: datetime` (UTC ISO-8601)

### `NormalizedDeal` (Engine Output)
- All `RawProduct` fields, plus:
- `discount_amount: float` (`regular_price - sale_price`)
- `discount_pct: float` (`round((discount_amount / regular_price) * 100, 1)`)
- `unit_qty: Optional[float]` (standardized to `kg`, `l`, or `pc`)
- `unit_type: Optional[Literal["kg", "l", "pc"]]`
- `unit_price: Optional[float]` (`sale_price / unit_qty`, e.g., BDT per kg)
- `is_staple: bool` (matched against `config/staples.json`)

### `StoreSummary` (Basket Break-Even Logic)
- `store_id: str`
- `status: Literal["ok", "failed"]`
- `error_message: Optional[str]`
- `deal_count: int`
- `transport_cost: float`
- `staple_savings_total: float` (sum of `discount_amount` for matched staples in stock)
- `net_trip_value: float` (`staple_savings_total - transport_cost`)
- `worth_the_trip: bool` (`net_trip_value > 0`)

## 4. Unit Normalization Rules (`engine/normalizer.py`)
Parse weight/volume from English and Bengali product titles using regex:
- Mass: `g`, `gm`, `gram`, `গ্রাম` -> divide by 1000 (`kg`); `kg`, `কেজি` -> `kg`.
- Volume: `ml`, `মিলি` -> divide by 1000 (`l`); `l`, `ltr`, `liter`, `litre`, `লিটার` -> `l`.
- Count: `pcs`, `pc`, `pack`, `টি`, `পিস` -> `pc`.
- Convert Bengali digits (`০-৯`) to ASCII (`0-9`) before parsing.
- If no unit is found, set `unit_qty = None`, `unit_type = None`, `unit_price = None`. Never crash.

## 5. Filtering & Ranking Rules (`engine/scorer.py`)
- Drop out-of-stock items (`in_stock == False`).
- Drop trivial discounts (`discount_pct < 5.0` AND `discount_amount < 15.0`).
- **Top Deals Tab:** Sort by `discount_pct` descending, tie-break by `discount_amount` descending.
- **Staples Tab:** Match product names (case-insensitive substring/keyword list in `config/staples.json`) for essentials: rice/চাল, soybean oil/তেল, egg/ডিম, chicken/মুরগি, lentil/ডাল, milk/দুধ, onion/পেঁয়াজ, potato/আলু, sugar/চিনি, flour/আটা.

## 6. Output Artifacts
1. **`docs/data/deals.json`**: Single static JSON file containing `generated_at`, `store_summaries[]`, `top_deals[]` (max 100), and `staple_deals[]`.
2. **Telegram Notification (`engine/notifier.py`)**: Sent only if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` env vars are set. Format:
   - Header: `Mirpur Deal Radar — YYYY-MM-DD`
   - Store status line (e.g., `Shwapno: Worth it (+140 BDT net) | Agora: Skip (-40 BDT)`)
   - Top 5 Staple Deals (Name, Sale Price, % Off, Unit Price, Store)
   - Link to GitHub Pages PWA.

## 7. Mobile PWA (`docs/`)
- Single-page static app: `docs/index.html`, `docs/manifest.json`, `docs/sw.js` (minimal cache-first shell, network-first `deals.json`).
- Zero build step: Tailwind CSS (CDN) + Alpine.js (CDN).
- Mobile-first layout (390px–430px viewport, dark mode default):
  - 3 Tabs: **Staples**, **Top Deals**, **By Store**.
  - Each deal card shows: Product Name, Store Badge, Sale Price (bold), Regular Price (strikethrough), `% OFF` pill, and `BDT/kg` or `BDT/L` unit price.