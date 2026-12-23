"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");

const BasketEngine = require(path.join(__dirname, "..", "docs", "js", "basket.js"));
const LIVE_DEALS_PATH = path.join(__dirname, "..", "docs", "data", "deals.json");
const LIVE_DEALS = JSON.parse(fs.readFileSync(LIVE_DEALS_PATH, "utf8"));

function makePayload(overrides = {}) {
  return {
    stores: BasketEngine.DEFAULT_STORES,
    store_summaries: BasketEngine.DEFAULT_STORES.map((s) => ({
      store_id: s.store_id,
      status: "ok",
      error_message: null,
      deal_count: 10,
      transport_cost: s.rickshaw_round_trip_bdt,
      staple_savings_total: 100,
      net_trip_value: 20,
      worth_the_trip: true
    })),
    watchlist: BasketEngine.WATCHLIST_CATALOG.map((w) => ({
      id: w.id,
      name: w.name,
      unit_type: w.unit_type
    })),
    watchlist_products: [],
    staple_deals: [],
    top_deals: [],
    ...overrides
  };
}

function makeSku(overrides = {}) {
  const current = overrides.current_price ?? 100;
  const original = overrides.original_price ?? current;
  const discountAmount = Math.max(0, original - current);
  const discountPct = original > 0 ? Math.round((discountAmount / original) * 1000) / 10 : 0;
  return {
    store_id: "shwapno",
    external_id: "sku-1",
    watchlist_id: "lal_atta",
    name: "Test Product 1kg",
    current_price: current,
    original_price: original,
    is_promo: current < original,
    discount_amount: discountAmount,
    discount_pct: discountPct,
    in_stock: true,
    unit_qty: 1,
    unit_type: "kg",
    unit_price: current,
    url: "https://example.com/p/1",
    image_url: null,
    source: current < original ? "promo" : "search",
    scraped_at: "2026-12-22T17:48:43Z",
    ...overrides
  };
}

test("parseBasketText parses comma/newline lines, units, multipliers, and Bengali aliases", () => {
  const input = [
    "2kg lal atta, 5L soybean oil",
    "1 dozen eggs",
    "500g masoor dal",
    "2 x 1L uht milk",
    "12 eggs",
    "২ কেজি মিনিকেট",
    "chinigura rice 1 kg",
    "250ml handwash",
    "egg noodles",
    "potato"
  ].join("\n");

  const items = BasketEngine.parseBasketText(input);
  assert.equal(items.length, 11);

  assert.equal(items[0].watchlistId, "lal_atta");
  assert.equal(items[0].qty, 2);
  assert.equal(items[0].unit, "kg");

  assert.equal(items[1].watchlistId, "soybean_oil");
  assert.equal(items[1].qty, 5);
  assert.equal(items[1].unit, "l");

  assert.equal(items[2].watchlistId, "eggs");
  assert.equal(items[2].qty, 12);
  assert.equal(items[2].unit, "pc");

  assert.equal(items[3].watchlistId, "masoor_dal");
  assert.equal(items[3].qty, 0.5);
  assert.equal(items[3].unit, "kg");

  assert.equal(items[4].watchlistId, "uht_milk");
  assert.equal(items[4].qty, 2);
  assert.equal(items[4].unit, "l");

  assert.equal(items[5].watchlistId, "eggs");
  assert.equal(items[5].qty, 12);
  assert.equal(items[5].unit, "pc");

  assert.equal(items[6].watchlistId, "miniket_rice");
  assert.equal(items[6].qty, 2);
  assert.equal(items[6].unit, "kg");

  // Must match chinigura_rice, NOT sugar
  assert.equal(items[7].watchlistId, "chinigura_rice");
  assert.equal(items[7].qty, 1);
  assert.equal(items[7].unit, "kg");

  assert.equal(items[8].watchlistId, "handwash");
  assert.equal(items[8].qty, 0.25);
  assert.equal(items[8].unit, "l");

  // Respects exclude_keywords: "egg noodles" must NOT match eggs
  assert.equal(items[9].watchlistId, null);
  assert.equal(items[9].queryText, "egg noodles");

  // Unlisted item
  assert.equal(items[10].watchlistId, null);
  assert.equal(items[10].qty, 1);
  assert.equal(items[10].unit, "pack");
});

test("parseBasketText distinguishes lal_atta from white_atta", () => {
  const items = BasketEngine.parseBasketText("1kg lal atta, 2kg atta, 1kg brown atta, 2kg whole wheat atta");
  assert.deepEqual(
    items.map((i) => i.watchlistId),
    ["lal_atta", "white_atta", "lal_atta", "lal_atta"]
  );
});

test("pack-size math avoids 5kg sack for 1kg request when 1kg/2kg packs exist", () => {
  const [req1kg] = BasketEngine.parseBasketText("1kg chinigura rice");
  const skus = [
    makeSku({
      external_id: "sack-5kg",
      watchlist_id: "chinigura_rice",
      name: "Chinigura Rice 5kg Bulk Sack",
      current_price: 800,
      unit_qty: 5,
      unit_type: "kg"
    }),
    makeSku({
      external_id: "pkt-2kg",
      watchlist_id: "chinigura_rice",
      name: "Chinigura Rice 2kg",
      current_price: 380,
      unit_qty: 2,
      unit_type: "kg"
    }),
    makeSku({
      external_id: "pkt-1kg",
      watchlist_id: "chinigura_rice",
      name: "Chinigura Rice 1kg",
      current_price: 195,
      unit_qty: 1,
      unit_type: "kg"
    })
  ];

  const picked = BasketEngine.selectBestWatchlistSku(req1kg, skus);
  assert.equal(picked.externalId, "pkt-1kg");
  assert.equal(picked.packsNeeded, 1);
  assert.equal(picked.lineSubtotal, 195);

  // For 2kg request, should pick cheapest exact-fit pack (1x2kg=380 beats 2x1kg=390)
  const [req2kg] = BasketEngine.parseBasketText("2kg chinigura rice");
  const picked2 = BasketEngine.selectBestWatchlistSku(req2kg, skus);
  assert.equal(picked2.externalId, "pkt-2kg");
  assert.equal(picked2.packsNeeded, 1);
  assert.equal(picked2.lineSubtotal, 380);
});

test("resolveProductPack handles Agora 60-65gm 12pcs egg quirk and excludes cat food", () => {
  const [reqDozen] = BasketEngine.parseBasketText("1 dozen eggs");
  const skus = [
    makeSku({
      store_id: "agora",
      external_id: "cat-food",
      watchlist_id: "eggs",
      name: "SmartHeart Kitten (Chicken Fish Egg & Milk) Cat Food 1.1kg (Thailand)",
      current_price: 1774,
      unit_qty: 1.1,
      unit_type: "kg"
    }),
    makeSku({
      store_id: "agora",
      external_id: "kazi-12",
      watchlist_id: "eggs",
      name: "Kazi firm egg 60-65gm pc pkt 12pcs",
      current_price: 200,
      unit_qty: 0.065,
      unit_type: "kg"
    })
  ];

  const picked = BasketEngine.selectBestWatchlistSku(reqDozen, skus);
  assert.equal(picked.externalId, "kazi-12");
  assert.equal(picked.packQty, 12);
  assert.equal(picked.packUnit, "pc");
  assert.equal(picked.packsNeeded, 1);
  assert.equal(picked.lineSubtotal, 200);
  // Cat food should NOT be included in swap options when compatible egg packs exist
  assert.equal(picked.swapOptions.some((o) => o.externalId === "cat-food"), false);
});

test("calculateDeliveryFee matches tiered thresholds for all 6 stores", () => {
  const byId = Object.fromEntries(BasketEngine.DEFAULT_STORES.map((s) => [s.store_id, s]));

  // Shwapno: 60 below 1500, free >= 1500
  let fee = BasketEngine.calculateDeliveryFee(byId.shwapno, 1000);
  assert.equal(fee.fee, 60);
  assert.equal(fee.freeDeliveryUnlocked, false);
  assert.equal(fee.note, "Add ৳500 more for free delivery");
  fee = BasketEngine.calculateDeliveryFee(byId.shwapno, 1500);
  assert.equal(fee.fee, 0);
  assert.equal(fee.freeDeliveryUnlocked, true);
  assert.equal(fee.note, "Free delivery unlocked");

  // Meena Bazar: 40 (0-499.99), 30 (500-1499.99), free >= 1500
  assert.equal(BasketEngine.calculateDeliveryFee(byId.meenabazar, 300).fee, 40);
  assert.equal(BasketEngine.calculateDeliveryFee(byId.meenabazar, 500).fee, 30);
  assert.equal(BasketEngine.calculateDeliveryFee(byId.meenabazar, 1200).note, "Add ৳300 more for free delivery");
  assert.equal(BasketEngine.calculateDeliveryFee(byId.meenabazar, 1500).fee, 0);
  assert.equal(BasketEngine.calculateDeliveryFee(byId.meenabazar, 1500).note, "Free delivery unlocked");

  // Agora: flat 60 always
  const agoraFee = BasketEngine.calculateDeliveryFee(byId.agora, 2500);
  assert.equal(agoraFee.fee, 60);
  assert.equal(agoraFee.freeDeliveryThreshold, null);
  assert.equal(agoraFee.note, "Flat ৳60 delivery");

  // Prince Bazar: 60 below 1450, free >= 1450
  assert.equal(BasketEngine.calculateDeliveryFee(byId.princebazar, 1449.99).fee, 60);
  assert.equal(BasketEngine.calculateDeliveryFee(byId.princebazar, 1400).note, "Add ৳50 more for free delivery");
  assert.equal(BasketEngine.calculateDeliveryFee(byId.princebazar, 1450).note, "Free delivery unlocked");

  // Unimart Online: flat 80 always
  const unimartFee = BasketEngine.calculateDeliveryFee(byId.unimart, 3000);
  assert.equal(unimartFee.fee, 80);
  assert.equal(unimartFee.freeDeliveryThreshold, null);
  assert.equal(unimartFee.note, "Flat ৳80 delivery");

  // Krishibid Bazaar: flat 50 always
  const kbFee = BasketEngine.calculateDeliveryFee(byId.krishibidbazaar, 3000);
  assert.equal(kbFee.fee, 50);
  assert.equal(kbFee.freeDeliveryThreshold, null);
  assert.equal(kbFee.note, "Flat ৳50 delivery");
});

test("online-only stores never win as physical trip and resolve 1LIT units", () => {
  const [reqOil] = BasketEngine.parseBasketText("1L soybean oil");
  const oilSku = makeSku({
    store_id: "unimart",
    external_id: "4279",
    watchlist_id: "soybean_oil",
    name: "FRESH SOYABEAN OIL 1LIT",
    current_price: 207,
    unit_qty: null,
    unit_type: null
  });
  const pickedOil = BasketEngine.selectBestWatchlistSku(reqOil, [oilSku]);
  assert.equal(pickedOil.packQty, 1);
  assert.equal(pickedOil.packUnit, "l");
  assert.equal(pickedOil.packsNeeded, 1);

  const payload = makePayload({
    watchlist_products: [
      makeSku({ store_id: "unimart", external_id: "u-1", watchlist_id: "sugar", name: "Sugar 1kg", current_price: 100 }),
      makeSku({ store_id: "krishibidbazaar", external_id: "k-1", watchlist_id: "sugar", name: "Sugar 1kg", current_price: 90 }),
      makeSku({ store_id: "shwapno", external_id: "s-1", watchlist_id: "sugar", name: "Sugar 1kg", current_price: 140 })
    ]
  });

  // Even with hassleBufferBdt = 0, online-only stores must never be picked as mode === "physical".
  const res = BasketEngine.evaluateBasket("1kg sugar", payload, { hassleBufferBdt: 0 });
  assert.equal(res.winner.storeId, "krishibidbazaar");
  assert.equal(res.winner.mode, "online");
  assert.equal(res.winner.onlineOnly, true);
  assert.equal(res.winner.cashTotal, 140); // 90 + 50 flat delivery

  const kbStore = res.stores.find((s) => s.storeId === "krishibidbazaar");
  const unimartStore = res.stores.find((s) => s.storeId === "unimart");
  assert.equal(kbStore.onlineOnly, true);
  assert.equal(kbStore.physicalTotal, null);
  assert.equal(kbStore.physicalTripFee, null);
  assert.equal(unimartStore.onlineOnly, true);
  assert.equal(unimartStore.physicalTotal, null);
  assert.equal(unimartStore.physicalTripFee, null);
});

test("coverage-first ranking ensures 4/4 beats a cheaper 3/4 store", () => {
  const payload = makePayload({
    watchlist_products: [
      // Shwapno has only 1 item super cheap
      makeSku({ store_id: "shwapno", external_id: "s-1", watchlist_id: "lal_atta", name: "Atta 1kg", current_price: 10 }),
      // Prince Bazar has both items (2/2) but more expensive
      makeSku({ store_id: "princebazar", external_id: "p-1", watchlist_id: "lal_atta", name: "Atta 1kg", current_price: 75 }),
      makeSku({ store_id: "princebazar", external_id: "p-2", watchlist_id: "sugar", name: "Sugar 1kg", current_price: 120 })
    ]
  });

  const res = BasketEngine.evaluateBasket("1kg lal atta, 1kg sugar", payload);
  assert.equal(res.winner.storeId, "princebazar");
  assert.equal(res.winner.coverageMatched, 2);
  assert.equal(res.winner.coverageTotal, 2);
  assert.equal(res.winner.isSoleCompleteStore, true);
  assert.equal(res.stores[0].storeId, "princebazar");
});

test("hassle_buffer_bdt favors online until physical saves at least buffer; free pickup & branch warnings set", () => {
  const payload = makePayload({
    watchlist_products: [
      // Shwapno (branch_pinned: false): subtotal 1500 -> online 1500 (free delivery), physical 1580
      makeSku({ store_id: "shwapno", external_id: "s-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 1500, unit_qty: 5, unit_type: "kg" }),
      // Meena Bazar (branch_pinned: true, supports_free_pickup: true): subtotal 1300 -> online 1330 (30 fee), physical 1390 (90 RT)
      // Physical cash savings vs best online (Meena Bazar 1330 vs 1390 -> negative; wait let's make Prince Bazar cheaper physically!)
      makeSku({ store_id: "meenabazar", external_id: "m-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 1450, unit_qty: 5, unit_type: "kg" }),
      // Agora: 1600 -> online 1660, physical 1700
      makeSku({ store_id: "agora", external_id: "a-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 1600, unit_qty: 5, unit_type: "kg" }),
      // Prince Bazar: 1400 -> online 1460 (60 fee), physical 1470 (70 RT)
      makeSku({ store_id: "princebazar", external_id: "p-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 1400, unit_qty: 5, unit_type: "kg" })
    ]
  });

  // Here Meena Bazar has subtotal 1450 (online 1480, physical 1540) and Prince Bazar has online 1460, physical 1470.
  // Best online is Prince Bazar (1460). Nobody beats it physically.
  // Now test a scenario where Meena Bazar has FREE delivery unlocked or lower fee? No: rickshaw RT (90) > delivery (<=60),
  // so physical beats online when a store's physical total is >= buffer below the best online total (e.g. online store has no free delivery vs lower physical RT).
  const payload2 = makePayload({
    stores: BasketEngine.DEFAULT_STORES.map((s) =>
      s.store_id === "meenabazar"
        ? { ...s, rickshaw_round_trip_bdt: 20, supports_free_pickup: true, branch_pinned: true }
        : s.store_id === "shwapno"
          ? { ...s, delivery_fee_tiers: [{ min_order_bdt: 0, max_order_bdt: null, fee_bdt: 200 }], free_delivery_threshold: null }
          : s
    ),
    watchlist_products: [
      makeSku({ store_id: "shwapno", external_id: "s-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 500, unit_qty: 5, unit_type: "kg" }),
      makeSku({ store_id: "meenabazar", external_id: "m-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 500, unit_qty: 5, unit_type: "kg" }),
      makeSku({ store_id: "agora", external_id: "a-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 700, unit_qty: 5, unit_type: "kg" }),
      makeSku({ store_id: "princebazar", external_id: "p-1", watchlist_id: "miniket_rice", name: "Rice 5kg", current_price: 700, unit_qty: 5, unit_type: "kg" })
    ]
  });

  // Meena Bazar online = 500 + 30 = 530; Meena Bazar physical (Order Online + Free Pickup) = 500 + 20 = 520.
  // Physical saves only 10 BDT -> with default buffer 150, Online wins!
  const resDefault = BasketEngine.evaluateBasket("5kg miniket rice", payload2, { hassleBufferBdt: 150 });
  assert.equal(resDefault.winner.mode, "online");
  assert.equal(resDefault.winner.storeId, "meenabazar");
  assert.equal(resDefault.winner.headline, "Order Online from Meena Bazar");

  // With buffer 10 BDT, Physical wins with "Order Online + Free Pickup" label!
  const resLowBuffer = BasketEngine.evaluateBasket("5kg miniket rice", payload2, { hassleBufferBdt: 10 });
  assert.equal(resLowBuffer.winner.mode, "physical");
  assert.equal(resLowBuffer.winner.storeId, "meenabazar");
  assert.equal(resLowBuffer.winner.physicalLabel, "Order Online + Free Pickup");
  assert.equal(resLowBuffer.winner.supportsFreePickup, true);

  // Branch warning appears only on unpinned stores (shwapno, agora)
  const shwapno = resDefault.stores.find((s) => s.storeId === "shwapno");
  const meena = resDefault.stores.find((s) => s.storeId === "meenabazar");
  assert.equal(shwapno.branchWarning, "Online catalog — Mirpur shelf stock/price may vary");
  assert.equal(meena.branchWarning, null);
});

test("unlisted items fall back to promo-only deals without corrupting regular-price totals", () => {
  const payload = makePayload({
    watchlist_products: [
      makeSku({ store_id: "shwapno", external_id: "s-atta", watchlist_id: "lal_atta", name: "Brown Atta 2kg", current_price: 130, unit_qty: 2, unit_type: "kg" }),
      makeSku({ store_id: "princebazar", external_id: "p-atta", watchlist_id: "lal_atta", name: "Brown Atta 2kg", current_price: 140, unit_qty: 2, unit_type: "kg" })
    ],
    top_deals: [
      {
        store_id: "shwapno",
        external_id: "d-choc",
        name: "Dairy Milk Chocolate 100g",
        regular_price: 200,
        sale_price: 120,
        in_stock: true,
        url: "https://example.com/choc",
        image_url: null,
        discount_amount: 80,
        discount_pct: 40,
        unit_qty: 0.1,
        unit_type: "kg",
        unit_price: 1200,
        is_staple: false
      }
    ]
  });

  const res = BasketEngine.evaluateBasket("2kg lal atta, dairy milk chocolate", payload);
  const shwapno = res.stores.find((s) => s.storeId === "shwapno");

  // Regular-price subtotal must ONLY reflect watchlist item (130), NOT promo-only chocolate (120)
  assert.equal(shwapno.matchedWatchlistCount, 1);
  assert.equal(shwapno.totalWatchlistCount, 1);
  assert.equal(shwapno.matchedSubtotal, 130);
  assert.equal(shwapno.onlineTotal, 190); // 130 + 60 delivery fee
  assert.equal(shwapno.promoOnlyItems.length, 1);
  assert.equal(shwapno.promoOnlyItems[0].promoOnlyTag, "Promo-only match (regular price unknown)");
  assert.equal(shwapno.promoOnlyItems[0].checkExpiryWarning, true); // 40% > 25%
  assert.equal(shwapno.promoOnlySubtotal, 120);
});

test("SKU swap recalculates subtotals, delivery threshold, and winner live", () => {
  const payload = makePayload({
    watchlist_products: [
      makeSku({ store_id: "shwapno", external_id: "s-cheap", watchlist_id: "soybean_oil", name: "Oil A 5L", current_price: 1000, unit_qty: 5, unit_type: "l" }),
      makeSku({ store_id: "shwapno", external_id: "s-exp", watchlist_id: "soybean_oil", name: "Oil B 5L", current_price: 1550, original_price: 2200, unit_qty: 5, unit_type: "l" }),
      makeSku({ store_id: "princebazar", external_id: "p-mid", watchlist_id: "soybean_oil", name: "Oil C 5L", current_price: 1100, unit_qty: 5, unit_type: "l" })
    ]
  });

  const before = BasketEngine.evaluateBasket("5L soybean oil", payload);
  assert.equal(before.winner.storeId, "shwapno");
  assert.equal(before.winner.cashTotal, 1060); // 1000 + 60 fee

  const lineId = before.stores.find((s) => s.storeId === "shwapno").matchedWatchlistItems[0].lineId;
  const after = BasketEngine.evaluateBasket("5L soybean oil", payload, {
    skuOverrides: { [`shwapno::${lineId}`]: "s-exp" }
  });

  const shwapnoAfter = after.stores.find((s) => s.storeId === "shwapno");
  assert.equal(shwapnoAfter.matchedSubtotal, 1550);
  assert.equal(shwapnoAfter.delivery.fee, 0); // Free delivery unlocked at >= 1500!
  assert.equal(shwapnoAfter.delivery.note, "Free delivery unlocked");
  assert.equal(shwapnoAfter.matchedWatchlistItems[0].isSwapped, true);
  assert.equal(shwapnoAfter.matchedWatchlistItems[0].checkExpiryWarning, true); // ~29.5% > 25%
  // Winner flips to Prince Bazar (1100 + 60 = 1160 < 1550)
  assert.equal(after.winner.storeId, "princebazar");
  assert.equal(after.winner.cashTotal, 1160);
});

test("live docs/data/deals.json smoke test with Friday 4-item basket", () => {
  const sample = "2kg lal atta, 5L soybean oil, 1 dozen eggs, 5kg miniket rice";
  const res = BasketEngine.evaluateBasket(sample, LIVE_DEALS);

  assert.equal(res.parsedItems.length, 4);
  assert.equal(res.watchlistItemsCount, 4);
  assert.equal(res.stores.length, 6);
  assert.ok(res.winner, "expected a winner store");
  assert.equal(res.winner.coverageMatched, 4);
  assert.equal(res.winner.coverageTotal, 4);
  assert.ok(res.winner.cashTotal > 1000 && res.winner.cashTotal < 3000, `unexpected total: ${res.winner.cashTotal}`);
  assert.equal(res.winner.mode, "online");
  assert.match(res.winner.headline, /^Order Online from /);

  // Verify every matched line has valid product link and positive subtotal
  const winStore = res.stores.find((s) => s.storeId === res.winner.storeId);
  assert.equal(winStore.matchedWatchlistItems.length, 4);
  for (const line of winStore.matchedWatchlistItems) {
    assert.ok(line.url.startsWith("http"), `missing url on ${line.name}`);
    assert.ok(line.lineSubtotal > 0, `invalid subtotal on ${line.name}`);
  }
});

test("performance: pre-indexed 6-item basket evaluates in under 25ms and matches unindexed output", () => {
  const sample6 = "2kg lal atta, 5L soybean oil, 1 dozen eggs, 5kg miniket rice, 1kg masoor dal, 1L uht milk";
  const samplePartial = "2kg lal atta, 5L soybean oil, 1 dozen eggs, 5kg miniket rice, 1kg masoor dal, 1L uht mil";

  const dealsIndex = BasketEngine.createDealsIndex(LIVE_DEALS);
  const t0 = performance.now();
  const indexedRes = BasketEngine.evaluateBasket(sample6, dealsIndex);
  const elapsed6Ms = performance.now() - t0;

  const t1 = performance.now();
  const partialRes = BasketEngine.evaluateBasket(samplePartial, dealsIndex);
  const elapsedPartialMs = performance.now() - t1;

  const rawRes = BasketEngine.evaluateBasket(sample6, LIVE_DEALS);

  assert.equal(indexedRes.parsedItems.length, 6);
  assert.equal(indexedRes.winner.coverageMatched, 6);
  assert.equal(indexedRes.winner.coverageTotal, 6);
  assert.deepEqual(indexedRes.winner, rawRes.winner);
  assert.equal(indexedRes.stores.length, rawRes.stores.length);
  for (let i = 0; i < indexedRes.stores.length; i++) {
    assert.equal(indexedRes.stores[i].storeId, rawRes.stores[i].storeId);
    assert.equal(indexedRes.stores[i].onlineTotal, rawRes.stores[i].onlineTotal);
    assert.equal(indexedRes.stores[i].physicalTotal, rawRes.stores[i].physicalTotal);
  }
  assert.equal(partialRes.parsedItems.length, 6);
  assert.ok(elapsed6Ms < 25, `expected 6-item pre-indexed eval < 25ms, got ${elapsed6Ms.toFixed(2)}ms`);
  assert.ok(elapsedPartialMs < 25, `expected partial-token pre-indexed eval < 25ms, got ${elapsedPartialMs.toFixed(2)}ms`);
});

test("shopUrl is populated on all stores, standard winners, promo-only winners, and falls back when omitted", () => {
  // All 6 default stores, DEFAULT_SHOP_URLS, and live deals.json entries have https:// URLs
  assert.equal(BasketEngine.DEFAULT_STORES.length, 6);
  for (const s of BasketEngine.DEFAULT_STORES) {
    assert.ok(typeof s.shop_url === "string" && s.shop_url.startsWith("https://"), `invalid default shop_url for ${s.store_id}`);
    assert.equal(BasketEngine.DEFAULT_SHOP_URLS[s.store_id], s.shop_url);
  }
  assert.equal(LIVE_DEALS.stores.length, 6);
  for (const s of LIVE_DEALS.stores) {
    assert.ok(typeof s.shop_url === "string" && s.shop_url.startsWith("https://"), `invalid live shop_url for ${s.store_id}`);
  }

  // Standard winner & all store results carry shopUrl
  const stdRes = BasketEngine.evaluateBasket("2kg lal atta, 5L soybean oil", LIVE_DEALS);
  assert.ok(stdRes.winner && stdRes.winner.shopUrl.startsWith("https://"));
  for (const st of stdRes.stores) {
    assert.equal(st.shopUrl, BasketEngine.DEFAULT_SHOP_URLS[st.storeId]);
  }

  // Promo-only winner carries shopUrl and onlineOnly
  const promoPayload = makePayload({
    top_deals: [
      {
        store_id: "agora",
        external_id: "d-choc",
        name: "Dairy Milk Chocolate 100g",
        regular_price: 200,
        sale_price: 120,
        in_stock: true,
        url: "https://agorasuperstores.com/choc",
        image_url: null,
        discount_amount: 80,
        discount_pct: 40,
        unit_qty: 0.1,
        unit_type: "kg",
        unit_price: 1200,
        is_staple: false
      }
    ]
  });
  const promoRes = BasketEngine.evaluateBasket("dairy milk chocolate", promoPayload);
  assert.equal(promoRes.isPromoOnlyBasket, true);
  assert.equal(promoRes.winner.storeId, "agora");
  assert.equal(promoRes.winner.shopUrl, "https://agorasuperstores.com");
  assert.equal(promoRes.winner.onlineOnly, false);

  // Fallback when payload.stores omits shop_url
  const noShopUrlPayload = makePayload({
    stores: BasketEngine.DEFAULT_STORES.map(({ shop_url, ...rest }) => rest),
    watchlist_products: [
      makeSku({ store_id: "princebazar", external_id: "p-1", watchlist_id: "sugar", name: "Sugar 1kg", current_price: 110 })
    ]
  });
  const fallbackRes = BasketEngine.evaluateBasket("1kg sugar", noShopUrlPayload);
  assert.equal(fallbackRes.winner.storeId, "princebazar");
  assert.equal(fallbackRes.winner.shopUrl, "https://princebazarbd.com");
  for (const st of fallbackRes.stores) {
    assert.equal(st.shopUrl, BasketEngine.DEFAULT_SHOP_URLS[st.storeId]);
  }
});

