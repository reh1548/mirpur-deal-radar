(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.BasketEngine = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const DEFAULT_HASSLE_BUFFER_BDT = 150;
  const EXPIRY_DISCOUNT_THRESHOLD_PCT = 25;
  const PROMO_ONLY_TAG = "Promo-only match (regular price unknown)";
  const BRANCH_WARNING_TEXT = "Online catalog — Mirpur shelf stock/price may vary";

  // Ordered with most common Friday staples first for quick-tap mobile chips.
  const WATCHLIST_CATALOG = [
    {
      id: "lal_atta",
      name: "Lal / Whole Wheat Atta",
      chipLabel: "Lal Atta",
      defaultSnippet: "2kg lal atta",
      unit_type: "weight",
      aliases: [
        "lal atta",
        "brown atta",
        "whole wheat atta",
        "wholewheat atta",
        "red atta",
        "লাল আটা"
      ],
      exclude_keywords: [
        "noodle", "noodles", "cracker", "crackers", "biscuit", "cookies",
        "bread", "toast", "rusk", "cake", "paratha", "roti", "rotti", "mix",
        "masala", "attar", "shak", "spinach", "chilli", "corn", "maida",
        "suji", "oats", "muesli", "cosmetic", "cream", "lotion", "soap",
        "shampoo", "perfume", "oil"
      ]
    },
    {
      id: "soybean_oil",
      name: "Soybean Oil",
      chipLabel: "Soybean Oil",
      defaultSnippet: "5L soybean oil",
      unit_type: "volume",
      aliases: [
        "soybean oil",
        "soyabean oil",
        "soya bean oil",
        "soya oil",
        "সয়াবিন তেল",
        "সয়াবিন তেল"
      ],
      exclude_keywords: [
        "tuna", "sardine", "mackerel", "fish", "canned", "hair oil",
        "baby oil", "body oil", "massage oil", "coconut oil", "mustard oil",
        "olive oil", "sunflower oil", "rice bran", "canola", "corn oil",
        "palm oil", "sesame oil", "essential oil", "soap", "shampoo",
        "cream", "lotion", "serum", "cosmetic", "pickle", "achar", "masala",
        "noodle", "noodles", "chips", "cracker", "crackers"
      ]
    },
    {
      id: "eggs",
      name: "Eggs",
      chipLabel: "Eggs",
      defaultSnippet: "1 dozen eggs",
      unit_type: "count",
      aliases: ["egg", "eggs", "ডিম"],
      exclude_keywords: [
        "noodle", "noodles", "pasta", "penne", "macaroni", "spaghetti",
        "eggplant", "brinjal", "begun", "mayonnaise", "mayo", "roll",
        "cake", "biscuit", "cookies", "cracker", "crackers", "bun", "bread",
        "pie", "pudding", "custard", "shampoo", "soap", "mask", "cream",
        "cosmetic", "masala", "curry", "powder", "chocolate", "kinder",
        "candy", "toy", "slicer", "beater", "whisk", "tray", "holder",
        "container", "mushroom", "omelette", "paratha", "fry", "chips",
        "snack", "sauce", "dressing", "sandwich", "lrm egg box"
      ]
    },
    {
      id: "miniket_rice",
      name: "Miniket Rice",
      chipLabel: "Miniket Rice",
      defaultSnippet: "5kg miniket rice",
      unit_type: "weight",
      aliases: ["miniket", "minicate", "jirashail", "মিনিকেট"],
      exclude_keywords: [
        "noodle", "noodles", "cracker", "crackers", "biscuit", "flour",
        "powder", "oil", "bran", "vinegar", "paper", "cooker", "masala",
        "mix", "chinigura", "basmati", "kalijira", "nazirshail", "puffed",
        "muri", "chira", "cosmetic", "soap", "shampoo"
      ]
    },
    {
      id: "masoor_dal",
      name: "Masoor Dal / Red Lentil",
      chipLabel: "Masoor Dal",
      defaultSnippet: "1kg masoor dal",
      unit_type: "weight",
      aliases: ["masoor", "mosur", "moshur", "musur", "red lentil", "মসুর"],
      exclude_keywords: [
        "dalda", "ডালডা", "bhaja", "fried", "chanachur", "snack", "chips",
        "cracker", "crackers", "biscuit", "noodle", "noodles", "soup",
        "masala", "mix", "khichuri", "papad", "badi", "bori", "besan",
        "moong", "mug", "chola", "boot", "mashkalai", "anchor", "khesari",
        "cosmetic"
      ]
    },
    {
      id: "uht_milk",
      name: "UHT Liquid Milk",
      chipLabel: "UHT Milk",
      defaultSnippet: "1L uht milk",
      unit_type: "volume",
      aliases: [
        "uht milk",
        "uht full cream",
        "uht liquid milk",
        "liquid milk",
        "pasteurized milk",
        "fresh milk",
        "তরল দুধ"
      ],
      exclude_keywords: [
        "powder", "milk powder", "condensed", "evaporated", "flavored",
        "flavoured", "chocolate", "strawberry", "mango", "banana",
        "vanilla", "coffee", "shake", "milkshake", "lassi", "yogurt",
        "doi", "curd", "coconut", "almond", "soy milk", "oat milk",
        "biscuit", "cracker", "crackers", "cookies", "cake", "candy",
        "toffee", "soap", "lotion", "body milk", "cleansing milk",
        "face wash", "face cream", "skin cream", "body cream", "cold cream",
        "hand cream", "shampoo", "cosmetic", "baby", "formula", "lactogen",
        "nan", "cerelac", "noodle", "noodles", "masala"
      ]
    },
    {
      id: "sugar",
      name: "Sugar",
      chipLabel: "Sugar",
      defaultSnippet: "1kg sugar",
      unit_type: "weight",
      aliases: ["sugar", "চিনি"],
      exclude_keywords: [
        "sugar free", "sugar-free", "sugarfree", "zero sugar",
        "zero calorie", "subs", "pitha", "no sugar", "low sugar",
        "less sugar", "sweetener", "stevia", "sucralose", "equal",
        "candyman", "candy", "tal misri", "misri", "sugarcandy",
        "chinigura", "চিনিগুড়া", "চিনিগুঁড়া", "চিনিমুক্ত", "biscuit",
        "cookies", "cracker", "crackers", "cake", "toast", "rusk", "bread",
        "coffee", "tea", "juice", "drink", "soda", "cola", "chocolate",
        "syrup", "jam", "jelly", "honey", "scrub", "body", "lip", "soap",
        "cosmetic", "noodle", "noodles", "cereal", "oats", "cornflakes",
        "masala", "gum", "mint"
      ]
    },
    {
      id: "salt",
      name: "Salt",
      chipLabel: "Salt",
      defaultSnippet: "1kg salt",
      unit_type: "weight",
      aliases: [
        "salt",
        "iodized salt",
        "table salt",
        "vacuum salt",
        "লবণ",
        "লবন"
      ],
      exclude_keywords: [
        "salted", "saltine", "nimki", "popcorn", "chips", "cracker",
        "crackers", "biscuit", "cookies", "nuts", "peanut", "cashew",
        "almond", "pistachio", "chanachur", "snack", "butter", "cheese",
        "pickle", "achar", "sauce", "masala", "chaat", "chat", "bath salt",
        "epsom", "scrub", "soap", "toothpaste", "mouthwash", "shampoo",
        "cosmetic", "noodle", "noodles", "soup", "fish", "dried", "shutki",
        "tamarind", "lemon", "shaker", "oral", "saline", "ors",
        "electrolyte", "eno"
      ]
    },
    {
      id: "white_atta",
      name: "White Atta",
      chipLabel: "White Atta",
      defaultSnippet: "2kg white atta",
      unit_type: "weight",
      aliases: ["atta", "আটা"],
      exclude_keywords: [
        "lal atta", "brown atta", "whole wheat", "wholewheat", "red atta",
        "লাল আটা", "attar", "noodle", "noodles", "cracker", "crackers",
        "biscuit", "cookies", "bread", "toast", "rusk", "cake", "paratha",
        "roti", "rotti", "mix", "masala", "maida", "suji", "besan",
        "gram flour", "rice flour", "corn flour", "soap", "shampoo",
        "cream", "lotion", "perfume", "oil", "cosmetic"
      ]
    },
    {
      id: "chinigura_rice",
      name: "Chinigura Rice",
      chipLabel: "Chinigura",
      defaultSnippet: "1kg chinigura rice",
      unit_type: "weight",
      aliases: ["chinigura", "chiningura", "চিনিগুড়া", "চিনিগুঁড়া"],
      exclude_keywords: [
        "noodle", "noodles", "cracker", "crackers", "biscuit", "flour",
        "powder", "oil", "bran", "vinegar", "paper", "cooker", "masala",
        "mix", "payesh", "firni", "khichuri", "biryani", "polao mix",
        "cosmetic", "soap", "shampoo"
      ]
    },
    {
      id: "mustard_oil",
      name: "Mustard Oil",
      chipLabel: "Mustard Oil",
      defaultSnippet: "1L mustard oil",
      unit_type: "volume",
      aliases: ["mustard oil", "sorishar tel", "sorisha tel", "সরিষার তেল"],
      exclude_keywords: [
        "hair oil", "baby oil", "body oil", "massage oil", "essential oil",
        "pickle", "achar", "sauce", "paste", "kasundi", "seed", "seeds",
        "powder", "masala", "soap", "shampoo", "cream", "lotion",
        "cosmetic", "soybean", "soyabean", "rice bran", "sunflower",
        "olive", "coconut", "chanachur", "muri", "chips", "cracker",
        "crackers", "noodle", "noodles"
      ]
    },
    {
      id: "powder_milk",
      name: "Powder Milk",
      chipLabel: "Powder Milk",
      defaultSnippet: "500g powder milk",
      unit_type: "weight",
      aliases: [
        "milk powder",
        "powder milk",
        "powdered milk",
        "full cream milk powder",
        "skimmed milk powder",
        "dairy milk powder",
        "গুঁড়া দুধ",
        "গুড়া দুধ"
      ],
      exclude_keywords: [
        "chocolate", "choco", "cocoa", "malt", "horlicks", "ovaltine",
        "complan", "milo", "bournvita", "coffee", "tea", "3 in 1", "3in1",
        "mix", "creamer", "whitener", "coconut", "almond", "soy", "baby",
        "infant", "formula", "lactogen", "nan", "biomil", "eldobaby",
        "cerelac", "biscuit", "cracker", "crackers", "cookies", "cake",
        "candy", "soap", "lotion", "face cream", "skin cream", "body cream",
        "cold cream", "hand cream", "face", "mask", "cosmetic", "masala",
        "coriander", "turmeric", "chilli", "curry", "baking", "custard",
        "ice cream", "kulfi", "falooda", "firni", "pudding", "noodle",
        "noodles"
      ]
    },
    {
      id: "butter_ghee",
      name: "Butter & Ghee",
      chipLabel: "Butter/Ghee",
      defaultSnippet: "200g ghee",
      unit_type: "weight",
      aliases: ["ghee", "butter", "ঘি", "মাখন"],
      exclude_keywords: [
        "biscuit", "cookies", "cookie", "cracker", "crackers", "toast",
        "rusk", "cake", "bread", "bun", "croissant", "pastry", "wafer",
        "waffle", "waffles", "chips", "popcorn", "peanut butter",
        "almond butter", "cocoa butter", "shea butter", "body butter",
        "lip butter", "lotion", "cream", "soap", "shampoo", "cosmetic",
        "butterscotch", "candy", "toffee", "chocolate", "noodle", "noodles",
        "masala", "chicken", "paneer", "garlic", "paratha", "roti", "naan",
        "halwa", "laddu", "sweet", "mishti", "semolina", "margarine",
        "knife", "dish", "paper"
      ]
    },
    {
      id: "tea",
      name: "Black Tea",
      chipLabel: "Black Tea",
      defaultSnippet: "500g tea",
      unit_type: "weight",
      aliases: ["tea", "cha", "চা"],
      exclude_keywords: [
        "green tea", "herbal tea", "lemon tea", "iced tea", "ice tea",
        "milk tea", "masala tea", "ginger tea", "chamomile", "mint tea",
        "tea tree", "face wash", "shampoo", "soap", "lotion", "cream",
        "oil", "serum", "cosmetic", "biscuit", "cookies", "cracker",
        "crackers", "toast", "rusk", "cake", "cup", "mug", "pot", "kettle",
        "strainer", "spoon", "infuser", "noodle", "noodles", "candy",
        "towel", "stain", "cleaner", "masala"
      ]
    },
    {
      id: "suji",
      name: "Suji / Semolina",
      chipLabel: "Suji",
      defaultSnippet: "500g suji",
      unit_type: "weight",
      aliases: ["suji", "sooji", "semolina", "সুজি"],
      exclude_keywords: [
        "biscuit", "cookies", "toast", "rusk", "cake", "halwa", "mix",
        "noodle", "noodles", "cracker", "crackers", "masala", "baby food",
        "cerelac", "cosmetic", "soap", "shampoo"
      ]
    },
    {
      id: "dishwash",
      name: "Dishwash",
      chipLabel: "Dishwash",
      defaultSnippet: "500ml dishwash",
      unit_type: "volume",
      aliases: [
        "dishwash",
        "dish wash",
        "dishwashing",
        "dish washing",
        "vim",
        "trix"
      ],
      exclude_keywords: [
        "pad", "sponge", "scrubber", "scrub", "brush", "wire", "steel",
        "mesh", "glove", "gloves", "towel", "cloth", "rack", "drainer",
        "holder", "dispenser", "machine", "tablet", "dishwasher salt",
        "rinse aid", "handwash", "hand wash", "laundry", "detergent",
        "toilet", "floor", "glass", "cosmetic", "shampoo", "noodle",
        "noodles", "cracker", "crackers", "masala"
      ]
    },
    {
      id: "laundry_detergent",
      name: "Laundry Detergent",
      chipLabel: "Detergent",
      defaultSnippet: "1kg detergent",
      unit_type: "weight",
      aliases: [
        "detergent",
        "det powder",
        "washing powder",
        "laundry liquid",
        "surf excel",
        "rin",
        "wheel",
        "tide",
        "ariel",
        "chaka",
        "fast wash",
        "ghari"
      ],
      exclude_keywords: [
        "dishwash", "dish wash", "handwash", "hand wash", "body wash",
        "face wash", "toilet", "floor", "glass", "bleach", "starch",
        "fabric softener", "conditioner", "comfort", "downy",
        "stain remover", "vanish", "soap bar", "beauty soap", "bath soap",
        "shampoo", "cosmetic", "brush", "clip", "bag", "basket", "hanger",
        "noodle", "noodles", "cracker", "crackers", "masala", "hair oil"
      ]
    },
    {
      id: "handwash",
      name: "Handwash",
      chipLabel: "Handwash",
      defaultSnippet: "200ml handwash",
      unit_type: "volume",
      aliases: [
        "handwash",
        "hand wash",
        "hand soap",
        "liquid hand",
        "hw"
      ],
      exclude_keywords: [
        "dishwash", "dish wash", "face wash", "facewash", "body wash",
        "bodywash", "mouthwash", "mouth wash", "car wash", "fast wash",
        "hair wash", "intimate wash", "baby wash", "detergent", "laundry",
        "toilet soap", "bath soap", "beauty soap", "bar soap", "sanitizer",
        "sanitiser", "lotion", "cream", "shampoo", "conditioner", "oil",
        "cosmetic", "dispenser", "stand", "noodle", "noodles", "cracker",
        "crackers", "masala"
      ]
    }
  ];

  const DEFAULT_STORES = [
    {
      store_id: "shwapno",
      display_name: "Shwapno",
      shop_url: "https://www.shwapno.com",
      location: "Mirpur 10 / 11 (Bata)",
      transport_type: "rickshaw_rt",
      transport_cost: 80.0,
      free_delivery_threshold: 1500.0,
      branch_pinned: false,
      online_only: false,
      rickshaw_round_trip_bdt: 80.0,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: false,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: 1499.99, fee_bdt: 60.0 },
        { min_order_bdt: 1500.0, max_order_bdt: null, fee_bdt: 0.0 }
      ]
    },
    {
      store_id: "meenabazar",
      display_name: "Meena Bazar",
      shop_url: "https://meenabazaronline.com",
      location: "Mirpur 10 / 12",
      transport_type: "rickshaw_rt",
      transport_cost: 90.0,
      free_delivery_threshold: 1500.0,
      branch_pinned: true,
      online_only: false,
      rickshaw_round_trip_bdt: 90.0,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: true,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: 499.99, fee_bdt: 40.0 },
        { min_order_bdt: 500.0, max_order_bdt: 1499.99, fee_bdt: 30.0 },
        { min_order_bdt: 1500.0, max_order_bdt: null, fee_bdt: 0.0 }
      ]
    },
    {
      store_id: "agora",
      display_name: "Agora",
      shop_url: "https://agorasuperstores.com",
      location: "ECB Chattar",
      transport_type: "rickshaw_rt",
      transport_cost: 100.0,
      free_delivery_threshold: null,
      branch_pinned: false,
      online_only: false,
      rickshaw_round_trip_bdt: 100.0,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: false,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: null, fee_bdt: 60.0 }
      ]
    },
    {
      store_id: "princebazar",
      display_name: "Prince Bazar",
      shop_url: "https://princebazarbd.com",
      location: "Mirpur Block-B",
      transport_type: "rickshaw_rt",
      transport_cost: 70.0,
      free_delivery_threshold: 1450.0,
      branch_pinned: true,
      online_only: false,
      rickshaw_round_trip_bdt: 70.0,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: false,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: 1449.99, fee_bdt: 60.0 },
        { min_order_bdt: 1450.0, max_order_bdt: null, fee_bdt: 0.0 }
      ]
    },
    {
      store_id: "unimart",
      display_name: "Unimart Online",
      shop_url: "https://www.unimart.online",
      location: "Dhaka Online (Gulshan-2 Hub)",
      transport_type: "delivery",
      transport_cost: 80.0,
      free_delivery_threshold: null,
      branch_pinned: false,
      online_only: true,
      rickshaw_round_trip_bdt: null,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: false,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: null, fee_bdt: 80.0 }
      ]
    },
    {
      store_id: "krishibidbazaar",
      display_name: "Krishibid Bazaar",
      shop_url: "https://krishibidbazaar.com",
      location: "Kazipara, Mirpur (Online Warehouse)",
      transport_type: "delivery",
      transport_cost: 50.0,
      free_delivery_threshold: null,
      branch_pinned: true,
      online_only: true,
      rickshaw_round_trip_bdt: null,
      hassle_buffer_bdt: 150.0,
      supports_free_pickup: false,
      delivery_fee_tiers: [
        { min_order_bdt: 0.0, max_order_bdt: null, fee_bdt: 50.0 }
      ]
    }
  ];

  const DEFAULT_SHOP_URLS = Object.freeze(
    Object.fromEntries(DEFAULT_STORES.map((s) => [s.store_id, s.shop_url]))
  );

  const UNIT_TYPE_TO_BASE = {
    weight: "kg",
    volume: "l",
    count: "pc"
  };

  const BENGALI_DIGITS = {
    "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4",
    "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9"
  };

  const STOP_WORDS = new Set(["of", "a", "an", "the", "for", "and", "or", "with", "in"]);

  const NUM_FMT_0 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  const NUM_FMT_1 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const NUM_FMT_2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const ASCII_RE = /^[\x00-\x7F]+$/;
  const NON_ALNUM_BN_RE = /[^a-z0-9\u0980-\u09ff]+/g;
  const TERM_MATCHER_CACHE = new Map();
  const ALIAS_INDEX_CACHE = new WeakMap();
  const PAYLOAD_INDEX_CACHE = new WeakMap();

  function round2(n) {
    return Math.round((Number(n) + Number.EPSILON) * 100) / 100;
  }

  function round3(n) {
    return Math.round((Number(n) + Number.EPSILON) * 1000) / 1000;
  }

  function normalizeDigits(str) {
    return String(str || "").replace(/[০-৯]/g, (ch) => BENGALI_DIGITS[ch] || ch);
  }

  function isAscii(str) {
    return ASCII_RE.test(str);
  }

  function escapeRegex(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function formatNum(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "0";
    const abs = Math.abs(num);
    if (Math.abs(abs - Math.round(abs)) < 0.005) {
      return NUM_FMT_0.format(abs);
    }
    if (Math.abs(abs * 10 - Math.round(abs * 10)) < 0.01) {
      return NUM_FMT_1.format(abs);
    }
    return NUM_FMT_2.format(abs);
  }

  function compileTermMatcher(term) {
    const t = String(term || "").trim().toLowerCase();
    if (!t) return null;
    const cached = TERM_MATCHER_CACHE.get(t);
    if (cached) return cached;
    const ascii = isAscii(t);
    const matcher = ascii
      ? {
          isAscii: true,
          termLower: t,
          re: new RegExp(`(?:^|[^a-z0-9])${escapeRegex(t)}(?:$|[^a-z0-9])`, "i")
        }
      : {
          isAscii: false,
          termLower: t,
          re: null
        };
    TERM_MATCHER_CACHE.set(t, matcher);
    return matcher;
  }

  function matchesCompiledTerm(textLower, matcher) {
    if (!matcher) return false;
    return matcher.isAscii ? matcher.re.test(textLower) : textLower.includes(matcher.termLower);
  }

  function containsTerm(textLower, term) {
    const matcher = compileTermMatcher(term);
    return matchesCompiledTerm(textLower, matcher);
  }

  function slugify(str) {
    const s = String(str || "")
      .toLowerCase()
      .replace(/[^a-z0-9\u0980-\u09ff]+/g, "-")
      .replace(/^-+|-+$/g, "");
    return s.slice(0, 32) || "item";
  }

  function mergeWatchlistCatalog(watchlistOverride) {
    if (!Array.isArray(watchlistOverride) || watchlistOverride.length === 0) {
      return WATCHLIST_CATALOG;
    }
    const baseById = new Map(WATCHLIST_CATALOG.map((item) => [item.id, item]));
    const merged = [];
    const seen = new Set();

    for (const entry of watchlistOverride) {
      if (!entry || !entry.id) continue;
      seen.add(entry.id);
      const base = baseById.get(entry.id);
      merged.push({
        id: entry.id,
        name: entry.name || (base && base.name) || entry.id,
        chipLabel: (base && base.chipLabel) || entry.name || entry.id,
        defaultSnippet: (base && base.defaultSnippet) || entry.name || entry.id,
        unit_type: entry.unit_type || (base && base.unit_type) || "weight",
        aliases: Array.isArray(entry.aliases) && entry.aliases.length > 0
          ? entry.aliases
          : (base ? base.aliases : [entry.name || entry.id]),
        exclude_keywords: Array.isArray(entry.exclude_keywords) && entry.exclude_keywords.length > 0
          ? entry.exclude_keywords
          : (base ? base.exclude_keywords : [])
      });
    }

    // Preserve any catalog items missing from a partial override.
    for (const base of WATCHLIST_CATALOG) {
      if (!seen.has(base.id)) {
        merged.push(base);
      }
    }
    return merged;
  }

  function normalizeQuantityAndUnit(rawQty, rawUnit) {
    const qty = Number(rawQty);
    if (!Number.isFinite(qty) || qty <= 0) return null;
    const u = String(rawUnit || "").trim().toLowerCase().replace(/\.+$/, "");

    if (["kg", "kgs", "kilo", "kilos", "kilogram", "kilograms", "কেজি"].includes(u)) {
      return { qty: round3(qty), unit: "kg" };
    }
    if (["g", "gm", "gms", "gram", "grams", "গ্রাম"].includes(u)) {
      return { qty: round3(qty / 1000), unit: "kg" };
    }
    if (["l", "lt", "ltr", "ltrs", "lit", "lits", "liter", "liters", "litre", "litres", "লিটার"].includes(u)) {
      return { qty: round3(qty), unit: "l" };
    }
    if (["ml", "mls", "মিলি"].includes(u)) {
      return { qty: round3(qty / 1000), unit: "l" };
    }
    if (["dozen", "doz", "dz", "ডজন"].includes(u)) {
      return { qty: round3(qty * 12), unit: "pc" };
    }
    if (["hali", "হালি"].includes(u)) {
      return { qty: round3(qty * 4), unit: "pc" };
    }
    if (["pc", "pcs", "piece", "pieces", "টি", "টা"].includes(u)) {
      return { qty: round3(qty), unit: "pc" };
    }
    if ([
      "pack", "packs", "pkt", "pkts", "packet", "packets",
      "bottle", "bottles", "btl", "box", "boxes", "jar", "jars",
      "bag", "bags", "প্যাকেট"
    ].includes(u)) {
      return { qty: round3(qty), unit: "pack" };
    }
    return null;
  }

  const UNIT_TOKEN_SOURCE = [
    "kilograms?", "kilos?", "kgs?", "কেজি",
    "grams?", "gms?", "gm", "g", "গ্রাম",
    "liters?", "litres?", "ltrs?", "ltr", "lits?", "lt", "l", "লিটার",
    "mls?", "মিলি",
    "dozen", "doz", "dz", "ডজন",
    "hali", "হালি",
    "pieces?", "pcs?", "টি", "টা",
    "packets?", "packs?", "pkts?", "bottles?", "btl", "boxes", "box", "jars?", "bags?", "প্যাকেট"
  ].join("|");

  const MULT_LEAD_RE = new RegExp(
    `^(\\d+(?:\\.\\d+)?)\\s*[x×]\\s*(\\d+(?:\\.\\d+)?)\\s*(${UNIT_TOKEN_SOURCE})\\.?(?=\\s|$)\\s*(.*)$`,
    "i"
  );
  const MULT_TRAIL_RE = new RegExp(
    `^(.*?)\\s+(\\d+(?:\\.\\d+)?)\\s*[x×]\\s*(\\d+(?:\\.\\d+)?)\\s*(${UNIT_TOKEN_SOURCE})\\.?$`,
    "i"
  );
  const LEAD_RE = new RegExp(
    `^(\\d+(?:\\.\\d+)?)\\s*(${UNIT_TOKEN_SOURCE})\\.?(?=\\s|$)\\s*(.*)$`,
    "i"
  );
  const TRAIL_RE = new RegExp(
    `^(.*?)[\\s\\-:]+(\\d+(?:\\.\\d+)?)\\s*(${UNIT_TOKEN_SOURCE})\\.?$`,
    "i"
  );
  const BARE_LEAD_RE = /^(\d+(?:\.\d+)?)\s+(.+)$/;
  const BARE_TRAIL_RE = /^(.+?)\s+(\d+(?:\.\d+)?)$/;

  function extractQtyAndUnit(rawLine) {
    const cleaned = normalizeDigits(rawLine).trim().replace(/\s+/g, " ");
    if (!cleaned) return { qty: null, unit: null, bareNumber: false, remainder: "" };

    // Pattern 1: leading multiplier "2 x 1L soybean oil" or "2x500g masoor dal"
    let m = cleaned.match(MULT_LEAD_RE);
    if (m) {
      const normalized = normalizeQuantityAndUnit(Number(m[1]) * Number(m[2]), m[3]);
      if (normalized) {
        return {
          qty: normalized.qty,
          unit: normalized.unit,
          bareNumber: false,
          remainder: (m[4] || "").replace(/^of\s+/i, "").trim()
        };
      }
    }

    // Pattern 2: trailing multiplier "soybean oil 2 x 1L"
    m = cleaned.match(MULT_TRAIL_RE);
    if (m && m[1].trim()) {
      const normalized = normalizeQuantityAndUnit(Number(m[2]) * Number(m[3]), m[4]);
      if (normalized) {
        return {
          qty: normalized.qty,
          unit: normalized.unit,
          bareNumber: false,
          remainder: m[1].trim()
        };
      }
    }

    // Pattern 3: leading qty + unit "2kg lal atta", "500 g masoor dal", "1 dozen eggs"
    m = cleaned.match(LEAD_RE);
    if (m && m[3].trim()) {
      const normalized = normalizeQuantityAndUnit(m[1], m[2]);
      if (normalized) {
        return {
          qty: normalized.qty,
          unit: normalized.unit,
          bareNumber: false,
          remainder: m[3].replace(/^of\s+/i, "").trim()
        };
      }
    }

    // Pattern 4: trailing qty + unit "lal atta 2kg", "eggs 1 dozen", "soybean oil - 5 L"
    m = cleaned.match(TRAIL_RE);
    if (m && m[1].trim()) {
      const normalized = normalizeQuantityAndUnit(m[2], m[3]);
      if (normalized) {
        return {
          qty: normalized.qty,
          unit: normalized.unit,
          bareNumber: false,
          remainder: m[1].replace(/[\s\-:]+$/, "").trim()
        };
      }
    }

    // Pattern 5: bare leading number "12 eggs" or "2 sugar"
    m = cleaned.match(BARE_LEAD_RE);
    if (m && m[2].trim()) {
      return {
        qty: round3(Number(m[1])),
        unit: null,
        bareNumber: true,
        remainder: m[2].trim()
      };
    }

    // Pattern 6: bare trailing number "eggs 12"
    m = cleaned.match(BARE_TRAIL_RE);
    if (m && m[1].trim()) {
      return {
        qty: round3(Number(m[2])),
        unit: null,
        bareNumber: true,
        remainder: m[1].trim()
      };
    }

    return { qty: null, unit: null, bareNumber: false, remainder: cleaned };
  }

  function buildAliasIndex(catalog) {
    const entries = [];
    for (const item of catalog) {
      const seenTerms = new Set();
      const candidates = [...(item.aliases || []), item.name];
      const compiledExcludes = [];
      for (const kw of item.exclude_keywords || []) {
        const m = compileTermMatcher(kw);
        if (m) compiledExcludes.push(m);
      }
      for (const rawTerm of candidates) {
        const term = String(rawTerm || "").trim().toLowerCase();
        if (!term || seenTerms.has(term)) continue;
        seenTerms.add(term);
        const matcher = compileTermMatcher(term);
        if (matcher) {
          entries.push({ item, term, len: term.length, matcher, compiledExcludes });
        }
      }
    }
    // Match longest aliases first so "lal atta" beats "atta" and "chinigura rice" beats "sugar".
    entries.sort((a, b) => b.len - a.len);
    return entries;
  }

  const DEFAULT_ALIAS_INDEX = buildAliasIndex(WATCHLIST_CATALOG);

  function getCachedAliasIndex(watchlistOverride) {
    if (!Array.isArray(watchlistOverride) || watchlistOverride.length === 0) {
      return DEFAULT_ALIAS_INDEX;
    }
    const cached = ALIAS_INDEX_CACHE.get(watchlistOverride);
    if (cached && cached.len === watchlistOverride.length) {
      return cached.aliasIndex;
    }
    const catalog = mergeWatchlistCatalog(watchlistOverride);
    const aliasIndex = buildAliasIndex(catalog);
    ALIAS_INDEX_CACHE.set(watchlistOverride, { len: watchlistOverride.length, catalog, aliasIndex });
    return aliasIndex;
  }

  function matchWatchlistItem(queryText, aliasIndex) {
    const qLower = String(queryText || "").trim().toLowerCase();
    if (!qLower) return null;

    for (const entry of aliasIndex) {
      if (!matchesCompiledTerm(qLower, entry.matcher)) continue;
      const excludes = entry.compiledExcludes;
      let isExcluded = false;
      for (let i = 0; i < excludes.length; i++) {
        if (matchesCompiledTerm(qLower, excludes[i])) {
          isExcluded = true;
          break;
        }
      }
      if (isExcluded) continue;
      return entry.item;
    }
    return null;
  }

  function parseBasketTextWithAliasIndex(text, aliasIndex) {
    if (!text || typeof text !== "string") return [];

    const rawLines = text
      .split(/[\r\n,;]+/)
      .map((s) => s.trim())
      .filter(Boolean);

    const parsed = [];
    for (let idx = 0; idx < rawLines.length; idx++) {
      const rawText = rawLines[idx];
      const extracted = extractQtyAndUnit(rawText);
      const queryText = (extracted.remainder || rawText).trim();
      const matched = matchWatchlistItem(queryText, aliasIndex);

      let qty = extracted.qty;
      let unit = extracted.unit;
      if (qty == null) {
        qty = 1;
        unit = "pack";
      } else if (extracted.bareNumber && unit == null) {
        unit = matched && matched.unit_type === "count" ? "pc" : "pack";
      }

      const watchlistId = matched ? matched.id : null;
      const lineId = `${idx}:${watchlistId || slugify(queryText)}`;

      parsed.push({
        lineId,
        rawText,
        queryText,
        qty,
        unit,
        watchlistId,
        watchlistName: matched ? matched.name : null,
        watchlistUnitType: matched ? matched.unit_type : null
      });
    }

    return parsed;
  }

  function parseBasketText(text, watchlistOverride) {
    const aliasIndex = getCachedAliasIndex(watchlistOverride);
    return parseBasketTextWithAliasIndex(text, aliasIndex);
  }

  function parsePackFromName(name, expectedUnit) {
    const s = normalizeDigits(String(name || "")).toLowerCase();
    if (!s) return null;

    if (expectedUnit === "pc") {
      // Fixes scraped SKUs like "Kazi firm egg 60-65gm pc pkt 12pcs" whose unit_qty is 0.065kg.
      const pcMatch = s.match(/(\d+)\s*(?:pcs?|pieces?)\b/);
      if (pcMatch) {
        const count = Number(pcMatch[1]);
        if (count > 0) return { qty: count, unit: "pc", inferred: true };
      }
      const dozMatch = s.match(/(?:^|[^a-z0-9])(\d+)?\s*(?:dozen|doz)\b/);
      if (dozMatch) {
        const mult = dozMatch[1] ? Number(dozMatch[1]) : 1;
        if (mult > 0) return { qty: mult * 12, unit: "pc", inferred: true };
      }
      if (/(?:\/\s*pc|per\s*\/?\s*pc|\bloose\b|\bper\s+piece\b)/i.test(s)) {
        return { qty: 1, unit: "pc", inferred: true };
      }
      return null;
    }

    if (expectedUnit === "kg") {
      const kgMatch = s.match(/(\d+(?:\.\d+)?)\s*(?:kgs?|kilos?|kilograms?)(?:\b|\.)/i);
      if (kgMatch) {
        const val = Number(kgMatch[1]);
        if (val > 0) return { qty: round3(val), unit: "kg", inferred: true };
      }
      const gMatch = s.match(/(\d+(?:\.\d+)?)\s*(?:gms?|gm|grams?|g)(?:\b|\.)/i);
      if (gMatch) {
        const val = Number(gMatch[1]);
        if (val > 0) return { qty: round3(val / 1000), unit: "kg", inferred: true };
      }
      if (/\bloose\b/i.test(s) && /\bkg\b/i.test(s)) {
        return { qty: 1, unit: "kg", inferred: true };
      }
      return null;
    }

    if (expectedUnit === "l") {
      const lMatch = s.match(/(\d+(?:\.\d+)?)\s*(?:liters?|litres?|ltrs?|ltr|lits?|lt|l)(?:\b|\.)/i);
      if (lMatch) {
        const val = Number(lMatch[1]);
        if (val > 0) return { qty: round3(val), unit: "l", inferred: true };
      }
      const mlMatch = s.match(/(\d+(?:\.\d+)?)\s*(?:mls?|ml)(?:\b|\.)/i);
      if (mlMatch) {
        const val = Number(mlMatch[1]);
        if (val > 0) return { qty: round3(val / 1000), unit: "l", inferred: true };
      }
      return null;
    }

    return null;
  }

  function resolveProductPack(product, expectedUnitType) {
    const expectedUnit = UNIT_TYPE_TO_BASE[expectedUnitType] || null;
    const rawQty = product && product.unit_qty != null ? Number(product.unit_qty) : null;
    const rawUnit = product && product.unit_type ? String(product.unit_type).toLowerCase() : null;
    const hasRawPack = rawQty != null && Number.isFinite(rawQty) && rawQty > 0 && rawUnit != null;

    if (expectedUnit === "pc") {
      if (hasRawPack && rawUnit === "pc") {
        return { qty: round3(rawQty), unit: "pc", compatible: true, inferred: false };
      }
      const fromName = parsePackFromName(product && product.name, "pc");
      if (fromName) {
        return { qty: fromName.qty, unit: "pc", compatible: true, inferred: true };
      }
      if (hasRawPack) {
        // Weight/volume SKU with no piece count (e.g., "Cat Food 1.1kg" leaked into eggs)
        return { qty: round3(rawQty), unit: rawUnit, compatible: false, inferred: false };
      }
      return { qty: null, unit: null, compatible: true, inferred: false };
    }

    if (expectedUnit === "kg" || expectedUnit === "l") {
      if (hasRawPack && rawUnit === expectedUnit) {
        return { qty: round3(rawQty), unit: expectedUnit, compatible: true, inferred: false };
      }
      const fromName = parsePackFromName(product && product.name, expectedUnit);
      if (fromName) {
        return { qty: fromName.qty, unit: expectedUnit, compatible: true, inferred: true };
      }
      if (hasRawPack) {
        return { qty: round3(rawQty), unit: rawUnit, compatible: false, inferred: false };
      }
      return { qty: null, unit: null, compatible: true, inferred: false };
    }

    if (hasRawPack) {
      return { qty: round3(rawQty), unit: rawUnit, compatible: true, inferred: false };
    }
    return { qty: null, unit: null, compatible: true, inferred: false };
  }

  function getUnitPrice(product) {
    return Number(product.current_price != null ? product.current_price : product.sale_price) || 0;
  }

  function getOriginalPrice(product) {
    return Number(product.original_price != null ? product.original_price : product.regular_price) || getUnitPrice(product);
  }

  function computePackFitFromPrecomputedPack(requestedQty, requestedUnit, pack, rawPrice, effectiveUnitPrice, effectiveUnitType) {
    const price = rawPrice;
    const reqQty = Number(requestedQty) > 0 ? Number(requestedQty) : 1;
    const isMeasurableRequest = requestedUnit === "kg" || requestedUnit === "l" || requestedUnit === "pc";

    let packsNeeded = 1;
    let deliveredQty = null;
    let overbuyQty = 0;
    let overbuyRatio = 0;
    let fitTier = 0;

    if (isMeasurableRequest && pack.qty != null && pack.qty > 0 && pack.unit === requestedUnit) {
      packsNeeded = Math.max(1, Math.ceil((reqQty - 1e-9) / pack.qty));
      deliveredQty = round3(packsNeeded * pack.qty);
      overbuyQty = round3(Math.max(0, deliveredQty - reqQty));
      overbuyRatio = reqQty > 0 ? overbuyQty / reqQty : 0;

      if (overbuyRatio <= 0.25 + 1e-9) {
        fitTier = 0;
      } else if (overbuyRatio <= 1.0 + 1e-9) {
        fitTier = 1;
      } else {
        fitTier = 2;
      }
    } else if (isMeasurableRequest) {
      packsNeeded = 1;
      fitTier = 3;
    } else {
      packsNeeded = Math.max(1, Math.round(reqQty));
      fitTier = pack.compatible ? 0 : 3;
    }

    return {
      packQty: pack.qty,
      packUnit: pack.unit,
      packCompatible: pack.compatible,
      packInferred: pack.inferred,
      packsNeeded,
      deliveredQty,
      overbuyQty,
      overbuyRatio: round3(overbuyRatio),
      fitTier,
      unitPrice: price,
      effectiveUnitPrice,
      effectiveUnitType,
      lineSubtotal: round2(packsNeeded * price)
    };
  }

  function computePackFit(requestedQty, requestedUnit, product, expectedUnitType) {
    const pack = resolveProductPack(product, expectedUnitType);
    const price = getUnitPrice(product);
    const effectiveUnitPrice = (pack.qty != null && pack.qty > 0 && pack.unit)
      ? round2(price / pack.qty)
      : (product.unit_price != null ? round2(product.unit_price) : null);
    const effectiveUnitType = pack.unit || product.unit_type || null;
    return computePackFitFromPrecomputedPack(requestedQty, requestedUnit, pack, price, effectiveUnitPrice, effectiveUnitType);
  }

  function normalizeOptionFromSku(sku, parsedItem, isPromoOnly) {
    const fit = computePackFit(
      parsedItem.qty,
      parsedItem.unit,
      sku,
      parsedItem.watchlistUnitType
    );
    const currentPrice = getUnitPrice(sku);
    const originalPrice = getOriginalPrice(sku);
    const discountPct = round2(sku.discount_pct != null ? sku.discount_pct : 0);
    const discountAmount = round2(
      sku.discount_amount != null
        ? sku.discount_amount
        : Math.max(0, originalPrice - currentPrice)
    );
    const isPromo = isPromoOnly
      ? true
      : (sku.is_promo != null ? Boolean(sku.is_promo) : currentPrice < originalPrice);

    return {
      externalId: String(sku.external_id),
      storeId: sku.store_id,
      watchlistId: sku.watchlist_id || null,
      name: sku.name,
      currentPrice: round2(currentPrice),
      originalPrice: round2(originalPrice),
      isPromo,
      discountPct,
      discountAmount,
      url: sku.url || "",
      imageUrl: sku.image_url || null,
      source: sku.source || (isPromoOnly ? "promo" : "search"),
      checkExpiryWarning: discountPct > EXPIRY_DISCOUNT_THRESHOLD_PCT,
      isPromoOnly: Boolean(isPromoOnly),
      promoOnlyTag: isPromoOnly ? PROMO_ONLY_TAG : null,
      ...fit
    };
  }

  function compareOptions(a, b) {
    if (a.fitTier !== b.fitTier) return a.fitTier - b.fitTier;
    if (a.lineSubtotal !== b.lineSubtotal) return a.lineSubtotal - b.lineSubtotal;
    if (a.overbuyRatio !== b.overbuyRatio) return a.overbuyRatio - b.overbuyRatio;
    if (a.packsNeeded !== b.packsNeeded) return a.packsNeeded - b.packsNeeded;
    if (a.currentPrice !== b.currentPrice) return a.currentPrice - b.currentPrice;
    return a.externalId.localeCompare(b.externalId);
  }

  function dedupeNameKey(opt) {
    const cleanName = String(opt.name || "").toLowerCase().replace(NON_ALNUM_BN_RE, " ").trim();
    return `${cleanName}|${opt.currentPrice}|${opt.packQty}|${opt.packUnit}`;
  }

  function buildOptionFromIndexedSku(indexedSku, parsedItem, isPromoOnly) {
    const fit = computePackFitFromPrecomputedPack(
      parsedItem.qty,
      parsedItem.unit,
      indexedSku.pack,
      indexedSku.unitPrice,
      indexedSku.effectiveUnitPrice,
      indexedSku.effectiveUnitType
    );
    return {
      externalId: indexedSku.externalId,
      storeId: indexedSku.storeId,
      watchlistId: indexedSku.watchlistId,
      name: indexedSku.name,
      currentPrice: indexedSku.currentPrice,
      originalPrice: indexedSku.originalPrice,
      isPromo: isPromoOnly ? true : indexedSku.isPromo,
      discountPct: indexedSku.discountPct,
      discountAmount: indexedSku.discountAmount,
      url: indexedSku.url,
      imageUrl: indexedSku.imageUrl,
      source: indexedSku.source || (isPromoOnly ? "promo" : "search"),
      checkExpiryWarning: indexedSku.checkExpiryWarning,
      isPromoOnly: Boolean(isPromoOnly),
      promoOnlyTag: isPromoOnly ? PROMO_ONLY_TAG : null,
      ...fit
    };
  }

  function indexSkuRecord(sku, expectedUnitType, isPromoOnly) {
    const rawPrice = getUnitPrice(sku);
    const rawOriginal = getOriginalPrice(sku);
    const currentPrice = round2(rawPrice);
    const originalPrice = round2(rawOriginal);
    const discountPct = round2(sku.discount_pct != null ? sku.discount_pct : 0);
    const discountAmount = round2(
      sku.discount_amount != null
        ? sku.discount_amount
        : Math.max(0, originalPrice - currentPrice)
    );
    const isPromo = isPromoOnly
      ? true
      : (sku.is_promo != null ? Boolean(sku.is_promo) : rawPrice < rawOriginal);
    const pack = resolveProductPack(sku, expectedUnitType);
    const effectiveUnitPrice = (pack.qty != null && pack.qty > 0 && pack.unit)
      ? round2(rawPrice / pack.qty)
      : (sku.unit_price != null ? round2(sku.unit_price) : null);
    const effectiveUnitType = pack.unit || sku.unit_type || null;
    const name = sku.name || "";
    const cleanName = String(name).toLowerCase().replace(NON_ALNUM_BN_RE, " ").trim();

    return {
      externalId: String(sku.external_id),
      storeId: sku.store_id,
      watchlistId: sku.watchlist_id || null,
      name,
      nameLower: isPromoOnly ? normalizeDigits(String(name)).toLowerCase() : "",
      unitPrice: rawPrice,
      currentPrice,
      originalPrice,
      isPromo,
      discountPct,
      discountAmount,
      url: sku.url || "",
      imageUrl: sku.image_url || null,
      source: sku.source || (isPromoOnly ? "promo" : "search"),
      checkExpiryWarning: discountPct > EXPIRY_DISCOUNT_THRESHOLD_PCT,
      pack,
      effectiveUnitPrice,
      effectiveUnitType,
      dedupeKey: `${cleanName}|${currentPrice}|${pack.qty}|${pack.unit}`
    };
  }

  function selectBestWatchlistSkuFromBucket(parsedItem, bucket, overrideExternalId) {
    if (!parsedItem || !bucket || !bucket.poolSkus || bucket.poolSkus.length === 0) {
      return null;
    }

    const poolSkus = bucket.poolSkus;
    const pool = new Array(poolSkus.length);
    for (let i = 0; i < poolSkus.length; i++) {
      const idxSku = poolSkus[i];
      const opt = buildOptionFromIndexedSku(idxSku, parsedItem, false);
      opt._dedupeKey = idxSku.dedupeKey;
      pool[i] = opt;
    }
    pool.sort(compareOptions);

    const overrideId = overrideExternalId != null ? String(overrideExternalId) : null;
    const overrideIdxSku = overrideId ? bucket.byExternalId.get(overrideId) || null : null;
    let overrideOpt = null;
    if (overrideIdxSku) {
      for (let i = 0; i < pool.length; i++) {
        if (pool[i].externalId === overrideId) {
          overrideOpt = pool[i];
          break;
        }
      }
      if (!overrideOpt) {
        overrideOpt = buildOptionFromIndexedSku(overrideIdxSku, parsedItem, false);
        overrideOpt._dedupeKey = overrideIdxSku.dedupeKey;
      }
    }

    // Collapse visually identical listings for a clean 1-tap Swap dropdown, keeping override if chosen.
    const seenKeys = new Set();
    const swapOptions = [];
    for (let i = 0; i < pool.length; i++) {
      const opt = pool[i];
      const key = opt._dedupeKey;
      if (seenKeys.has(key)) {
        if (overrideOpt && opt.externalId === overrideOpt.externalId) {
          swapOptions.push(opt);
        }
        continue;
      }
      seenKeys.add(key);
      swapOptions.push(opt);
    }

    if (overrideOpt && !swapOptions.some((o) => o.externalId === overrideOpt.externalId)) {
      swapOptions.unshift(overrideOpt);
    }

    const selected = overrideOpt || pool[0];
    const isSwapped = Boolean(overrideOpt);

    return {
      ...selected,
      lineId: parsedItem.lineId,
      rawText: parsedItem.rawText,
      requestedQty: parsedItem.qty,
      requestedUnit: parsedItem.unit,
      watchlistName: parsedItem.watchlistName,
      isSwapped,
      swapOptions
    };
  }

  function selectBestWatchlistSku(parsedItem, storeProducts, overrideExternalId) {
    if (!parsedItem || !parsedItem.watchlistId || !Array.isArray(storeProducts)) {
      return null;
    }

    const byExternalId = new Map();
    const compatibleSkus = [];
    const allSkus = [];
    for (const p of storeProducts) {
      if (!p || p.in_stock === false) continue;
      if (p.watchlist_id !== parsedItem.watchlistId) continue;
      const extId = String(p.external_id);
      if (byExternalId.has(extId)) continue;
      const indexed = indexSkuRecord(p, parsedItem.watchlistUnitType, false);
      byExternalId.set(extId, indexed);
      allSkus.push(indexed);
      if (indexed.pack.compatible) {
        compatibleSkus.push(indexed);
      }
    }

    if (byExternalId.size === 0) return null;

    const bucket = {
      byExternalId,
      poolSkus: compatibleSkus.length > 0 ? compatibleSkus : allSkus
    };
    return selectBestWatchlistSkuFromBucket(parsedItem, bucket, overrideExternalId);
  }

  function extractQueryTokens(queryText) {
    return normalizeDigits(String(queryText || ""))
      .toLowerCase()
      .split(NON_ALNUM_BN_RE)
      .filter((tok) => tok.length >= 2 && !STOP_WORDS.has(tok));
  }

  function matchUnlistedPromoIndexed(parsedItem, indexedDeals) {
    if (!parsedItem || !Array.isArray(indexedDeals) || indexedDeals.length === 0) {
      return null;
    }
    const tokens = extractQueryTokens(parsedItem.queryText);
    if (tokens.length === 0) return null;

    const candidates = [];
    for (let i = 0; i < indexedDeals.length; i++) {
      const deal = indexedDeals[i];
      const nameLower = deal.nameLower;
      let allMatch = true;
      for (let j = 0; j < tokens.length; j++) {
        if (!nameLower.includes(tokens[j])) {
          allMatch = false;
          break;
        }
      }
      if (!allMatch) continue;
      candidates.push(buildOptionFromIndexedSku(deal, parsedItem, true));
    }

    if (candidates.length === 0) return null;
    candidates.sort(compareOptions);
    const selected = candidates[0];

    return {
      ...selected,
      lineId: parsedItem.lineId,
      rawText: parsedItem.rawText,
      requestedQty: parsedItem.qty,
      requestedUnit: parsedItem.unit,
      isPromoOnly: true,
      promoOnlyTag: PROMO_ONLY_TAG,
      swapOptions: candidates.slice(0, 12)
    };
  }

  function matchUnlistedPromo(parsedItem, storeDeals) {
    if (!parsedItem || !Array.isArray(storeDeals) || storeDeals.length === 0) {
      return null;
    }
    const tokens = extractQueryTokens(parsedItem.queryText);
    if (tokens.length === 0) return null;

    const seen = new Set();
    const candidates = [];
    for (let i = 0; i < storeDeals.length; i++) {
      const deal = storeDeals[i];
      if (!deal || deal.in_stock === false) continue;
      const extId = String(deal.external_id);
      if (seen.has(extId)) continue;
      const nameLower = normalizeDigits(String(deal.name || "")).toLowerCase();
      let allMatch = true;
      for (let j = 0; j < tokens.length; j++) {
        if (!nameLower.includes(tokens[j])) {
          allMatch = false;
          break;
        }
      }
      if (!allMatch) continue;
      seen.add(extId);
      candidates.push(normalizeOptionFromSku(deal, parsedItem, true));
    }

    if (candidates.length === 0) return null;
    candidates.sort(compareOptions);
    const selected = candidates[0];

    return {
      ...selected,
      lineId: parsedItem.lineId,
      rawText: parsedItem.rawText,
      requestedQty: parsedItem.qty,
      requestedUnit: parsedItem.unit,
      isPromoOnly: true,
      promoOnlyTag: PROMO_ONLY_TAG,
      swapOptions: candidates.slice(0, 12)
    };
  }

  function getFreeDeliveryThreshold(storeConfig) {
    const tiers = Array.isArray(storeConfig && storeConfig.delivery_fee_tiers)
      ? storeConfig.delivery_fee_tiers
      : [];
    const freeTiers = tiers
      .filter((t) => Number(t.fee_bdt) === 0)
      .sort((a, b) => Number(a.min_order_bdt) - Number(b.min_order_bdt));
    if (freeTiers.length > 0) {
      return Number(freeTiers[0].min_order_bdt);
    }
    if (storeConfig && storeConfig.free_delivery_threshold != null) {
      return Number(storeConfig.free_delivery_threshold);
    }
    return null;
  }

  function calculateDeliveryFee(storeConfig, subtotalBdt) {
    const subtotal = round2(Math.max(0, Number(subtotalBdt) || 0));
    const hasPrecomputed = storeConfig && storeConfig._sortedDeliveryTiers !== undefined;
    const freeThreshold = hasPrecomputed
      ? storeConfig._freeDeliveryThreshold
      : getFreeDeliveryThreshold(storeConfig);

    if (subtotal <= 0) {
      return {
        fee: 0,
        freeDeliveryThreshold: freeThreshold,
        freeDeliveryUnlocked: false,
        amountToFreeDelivery: freeThreshold,
        note: freeThreshold != null
          ? `Add ৳${formatNum(freeThreshold)} more for free delivery`
          : "No items matched"
      };
    }

    const tiers = hasPrecomputed
      ? storeConfig._sortedDeliveryTiers
      : (Array.isArray(storeConfig && storeConfig.delivery_fee_tiers)
          ? [...storeConfig.delivery_fee_tiers].sort((a, b) => Number(b.min_order_bdt) - Number(a.min_order_bdt))
          : []);

    let fee = 0;
    for (let i = 0; i < tiers.length; i++) {
      const tier = tiers[i];
      const min = Number(tier.min_order_bdt) || 0;
      const max = tier.max_order_bdt == null ? null : Number(tier.max_order_bdt);
      if (subtotal >= min && (max === null || subtotal <= max)) {
        fee = round2(Number(tier.fee_bdt) || 0);
        break;
      }
    }

    if (freeThreshold == null) {
      return {
        fee,
        freeDeliveryThreshold: null,
        freeDeliveryUnlocked: fee === 0,
        amountToFreeDelivery: null,
        note: fee === 0 ? "Free delivery unlocked" : `Flat ৳${formatNum(fee)} delivery`
      };
    }

    if (fee === 0) {
      return {
        fee: 0,
        freeDeliveryThreshold: freeThreshold,
        freeDeliveryUnlocked: true,
        amountToFreeDelivery: 0,
        note: "Free delivery unlocked"
      };
    }

    const amountToFree = round2(Math.max(0, freeThreshold - subtotal));
    return {
      fee,
      freeDeliveryThreshold: freeThreshold,
      freeDeliveryUnlocked: false,
      amountToFreeDelivery: amountToFree,
      note: `Add ৳${formatNum(amountToFree)} more for free delivery`
    };
  }

  function resolveStoresList(payload) {
    if (payload && Array.isArray(payload.stores) && payload.stores.length > 0) {
      return payload.stores;
    }
    return DEFAULT_STORES;
  }

  function createDealsIndex(payload) {
    const rawStoresList = resolveStoresList(payload);
    const storesList = rawStoresList.map((storeConfig) => {
      const sortedDeliveryTiers = Array.isArray(storeConfig && storeConfig.delivery_fee_tiers)
        ? [...storeConfig.delivery_fee_tiers].sort((a, b) => Number(b.min_order_bdt) - Number(a.min_order_bdt))
        : [];
      const freeDeliveryThreshold = getFreeDeliveryThreshold(storeConfig);
      const onlineOnly = Boolean(storeConfig.online_only || storeConfig.transport_type === "delivery");
      const rickshawFee = onlineOnly
        ? null
        : round2(
            storeConfig.rickshaw_round_trip_bdt != null
              ? Number(storeConfig.rickshaw_round_trip_bdt)
              : (Number(storeConfig.transport_cost) || 0)
          );
      return {
        ...storeConfig,
        _sortedDeliveryTiers: sortedDeliveryTiers,
        _freeDeliveryThreshold: freeDeliveryThreshold,
        _onlineOnly: onlineOnly,
        _rickshawFee: rickshawFee,
        _supportsFreePickup: onlineOnly ? false : Boolean(storeConfig.supports_free_pickup),
        _branchPinned: Boolean(storeConfig.branch_pinned)
      };
    });

    const watchlistOverride = payload && payload.watchlist;
    const hasCustomWatchlist = Array.isArray(watchlistOverride) && watchlistOverride.length > 0;
    const catalog = hasCustomWatchlist ? mergeWatchlistCatalog(watchlistOverride) : WATCHLIST_CATALOG;
    const aliasIndex = hasCustomWatchlist ? getCachedAliasIndex(watchlistOverride) : DEFAULT_ALIAS_INDEX;

    const unitTypeById = new Map();
    for (let i = 0; i < catalog.length; i++) {
      unitTypeById.set(catalog[i].id, catalog[i].unit_type);
    }

    const watchlistProducts = (payload && Array.isArray(payload.watchlist_products)) ? payload.watchlist_products : [];
    const watchlistByStoreAndId = new Map();
    for (let i = 0; i < watchlistProducts.length; i++) {
      const p = watchlistProducts[i];
      if (!p || !p.store_id || !p.watchlist_id || p.in_stock === false) continue;

      let storeMap = watchlistByStoreAndId.get(p.store_id);
      if (!storeMap) {
        storeMap = new Map();
        watchlistByStoreAndId.set(p.store_id, storeMap);
      }

      let bucket = storeMap.get(p.watchlist_id);
      if (!bucket) {
        bucket = { byExternalId: new Map(), allSkus: [], compatibleSkus: [], poolSkus: [] };
        storeMap.set(p.watchlist_id, bucket);
      }

      const extId = String(p.external_id);
      if (bucket.byExternalId.has(extId)) continue;

      const expectedUnitType = unitTypeById.get(p.watchlist_id) || null;
      const indexed = indexSkuRecord(p, expectedUnitType, false);
      bucket.byExternalId.set(extId, indexed);
      bucket.allSkus.push(indexed);
      if (indexed.pack.compatible) {
        bucket.compatibleSkus.push(indexed);
      }
    }

    // Finalize poolSkus once per (store, watchlist_id) bucket.
    for (const storeMap of watchlistByStoreAndId.values()) {
      for (const bucket of storeMap.values()) {
        bucket.poolSkus = bucket.compatibleSkus.length > 0 ? bucket.compatibleSkus : bucket.allSkus;
        delete bucket.allSkus;
        delete bucket.compatibleSkus;
      }
    }

    // Staple deals before top deals so higher-relevance promos deduplicate first.
    const stapleDeals = (payload && Array.isArray(payload.staple_deals)) ? payload.staple_deals : [];
    const topDeals = (payload && Array.isArray(payload.top_deals)) ? payload.top_deals : [];
    const dealsByStore = new Map();
    const seenDealIdsByStore = new Map();

    const addDealList = (list) => {
      for (let i = 0; i < list.length; i++) {
        const deal = list[i];
        if (!deal || !deal.store_id || deal.in_stock === false) continue;
        let seen = seenDealIdsByStore.get(deal.store_id);
        if (!seen) {
          seen = new Set();
          seenDealIdsByStore.set(deal.store_id, seen);
        }
        const extId = String(deal.external_id);
        if (seen.has(extId)) continue;
        seen.add(extId);

        let arr = dealsByStore.get(deal.store_id);
        if (!arr) {
          arr = [];
          dealsByStore.set(deal.store_id, arr);
        }
        arr.push(indexSkuRecord(deal, null, true));
      }
    };
    addDealList(stapleDeals);
    addDealList(topDeals);

    const summaryByStore = new Map();
    const summaries = (payload && Array.isArray(payload.store_summaries)) ? payload.store_summaries : [];
    for (let i = 0; i < summaries.length; i++) {
      const s = summaries[i];
      if (s && s.store_id) summaryByStore.set(s.store_id, s);
    }

    return {
      __isBasketDealsIndex: true,
      storesList,
      catalog,
      aliasIndex,
      unitTypeById,
      watchlistByStoreAndId,
      dealsByStore,
      summaryByStore,
      wpLen: watchlistProducts.length,
      sdLen: stapleDeals.length,
      tdLen: topDeals.length,
      stLen: payload && Array.isArray(payload.stores) ? payload.stores.length : 0,
      wlLen: hasCustomWatchlist ? watchlistOverride.length : 0,
      sumLen: summaries.length
    };
  }

  function getOrCreateDealsIndex(payloadOrIndex) {
    if (payloadOrIndex && payloadOrIndex.__isBasketDealsIndex) {
      return payloadOrIndex;
    }
    if (!payloadOrIndex || typeof payloadOrIndex !== "object") {
      return createDealsIndex(null);
    }
    const cached = PAYLOAD_INDEX_CACHE.get(payloadOrIndex);
    if (cached) {
      const wpLen = Array.isArray(payloadOrIndex.watchlist_products) ? payloadOrIndex.watchlist_products.length : 0;
      const sdLen = Array.isArray(payloadOrIndex.staple_deals) ? payloadOrIndex.staple_deals.length : 0;
      const tdLen = Array.isArray(payloadOrIndex.top_deals) ? payloadOrIndex.top_deals.length : 0;
      const stLen = Array.isArray(payloadOrIndex.stores) ? payloadOrIndex.stores.length : 0;
      const wlLen = Array.isArray(payloadOrIndex.watchlist) ? payloadOrIndex.watchlist.length : 0;
      const sumLen = Array.isArray(payloadOrIndex.store_summaries) ? payloadOrIndex.store_summaries.length : 0;
      if (
        cached.wpLen === wpLen &&
        cached.sdLen === sdLen &&
        cached.tdLen === tdLen &&
        cached.stLen === stLen &&
        cached.wlLen === wlLen &&
        cached.sumLen === sumLen
      ) {
        return cached;
      }
    }
    const index = createDealsIndex(payloadOrIndex);
    PAYLOAD_INDEX_CACHE.set(payloadOrIndex, index);
    return index;
  }

  function buildStoreResult(storeConfig, parsedItems, watchlistByStoreAndId, dealsByStore, summaryByStore, skuOverrides) {
    const storeId = storeConfig.store_id;
    const summary = summaryByStore.get(storeId) || null;
    const status = summary ? summary.status : "ok";
    const errorMessage = summary ? summary.error_message : null;
    const storeBuckets = watchlistByStoreAndId.get(storeId) || null;
    const storeDeals = dealsByStore.get(storeId) || [];

    const matchedWatchlistItems = [];
    const missingWatchlistItems = [];
    const promoOnlyItems = [];
    const missingUnlistedItems = [];

    for (let i = 0; i < parsedItems.length; i++) {
      const item = parsedItems[i];
      if (item.watchlistId) {
        const overrideKey = `${storeId}::${item.lineId}`;
        const overrideId = skuOverrides && skuOverrides[overrideKey] ? skuOverrides[overrideKey] : null;
        const bucket = storeBuckets ? storeBuckets.get(item.watchlistId) : null;
        const match = bucket ? selectBestWatchlistSkuFromBucket(item, bucket, overrideId) : null;
        if (match) {
          matchedWatchlistItems.push(match);
        } else {
          missingWatchlistItems.push({
            lineId: item.lineId,
            rawText: item.rawText,
            qty: item.qty,
            unit: item.unit,
            watchlistId: item.watchlistId,
            watchlistName: item.watchlistName
          });
        }
      } else {
        const promoMatch = matchUnlistedPromoIndexed(item, storeDeals);
        if (promoMatch) {
          promoOnlyItems.push(promoMatch);
        } else {
          missingUnlistedItems.push({
            lineId: item.lineId,
            rawText: item.rawText,
            qty: item.qty,
            unit: item.unit
          });
        }
      }
    }

    const totalWatchlistCount = matchedWatchlistItems.length + missingWatchlistItems.length;
    const matchedWatchlistCount = matchedWatchlistItems.length;
    let matchedSubtotalRaw = 0;
    let regularSavingsRaw = 0;
    let swapCount = 0;
    for (let i = 0; i < matchedWatchlistItems.length; i++) {
      const line = matchedWatchlistItems[i];
      matchedSubtotalRaw += line.lineSubtotal;
      const diff = (line.originalPrice - line.currentPrice) * line.packsNeeded;
      if (diff > 0) regularSavingsRaw += diff;
      if (line.isSwapped) swapCount++;
    }
    const matchedSubtotal = round2(matchedSubtotalRaw);
    const regularSavings = round2(regularSavingsRaw);

    let promoOnlySubtotalRaw = 0;
    for (let i = 0; i < promoOnlyItems.length; i++) {
      promoOnlySubtotalRaw += promoOnlyItems[i].lineSubtotal;
    }
    const promoOnlySubtotal = round2(promoOnlySubtotalRaw);

    const delivery = calculateDeliveryFee(storeConfig, matchedSubtotal);
    const onlineOnly = storeConfig._onlineOnly !== undefined
      ? storeConfig._onlineOnly
      : Boolean(storeConfig.online_only || storeConfig.transport_type === "delivery");
    const rickshawFee = onlineOnly
      ? null
      : (storeConfig._rickshawFee !== undefined
          ? storeConfig._rickshawFee
          : round2(
              storeConfig.rickshaw_round_trip_bdt != null
                ? Number(storeConfig.rickshaw_round_trip_bdt)
                : (Number(storeConfig.transport_cost) || 0)
            ));
    const supportsFreePickup = onlineOnly
      ? false
      : (storeConfig._supportsFreePickup !== undefined
          ? storeConfig._supportsFreePickup
          : Boolean(storeConfig.supports_free_pickup));
    const branchPinned = storeConfig._branchPinned !== undefined
      ? storeConfig._branchPinned
      : Boolean(storeConfig.branch_pinned);

    const onlineTotal = matchedWatchlistCount > 0 ? round2(matchedSubtotal + delivery.fee) : 0;
    const physicalTotal = (!onlineOnly && matchedWatchlistCount > 0)
      ? round2(matchedSubtotal + rickshawFee)
      : null;

    return {
      storeId,
      displayName: storeConfig.display_name || storeId,
      shopUrl: storeConfig.shop_url || DEFAULT_SHOP_URLS[storeId] || null,
      location: storeConfig.location || "Mirpur",
      status,
      errorMessage,
      branchPinned,
      branchWarning: branchPinned ? null : BRANCH_WARNING_TEXT,
      onlineOnly,
      supportsFreePickup,
      physicalLabel: onlineOnly
        ? "Online Delivery Only"
        : (supportsFreePickup ? "Order Online + Free Pickup" : "Physical Trip"),
      rickshawRoundTripBdt: rickshawFee,
      deliveryFeeTiers: storeConfig.delivery_fee_tiers || [],
      matchedWatchlistCount,
      totalWatchlistCount,
      coverageRatio: totalWatchlistCount > 0 ? matchedWatchlistCount / totalWatchlistCount : 0,
      isComplete: totalWatchlistCount > 0 && matchedWatchlistCount === totalWatchlistCount,
      matchedSubtotal,
      regularSavings,
      delivery,
      onlineTotal,
      physicalTripFee: rickshawFee,
      physicalTotal,
      matchedWatchlistItems,
      missingWatchlistItems,
      promoOnlyItems,
      promoOnlySubtotal,
      missingUnlistedItems,
      swapCount
    };
  }

  function compareOnlineBest(a, b) {
    if (a.onlineTotal !== b.onlineTotal) return a.onlineTotal - b.onlineTotal;
    if (a.branchPinned !== b.branchPinned) return a.branchPinned ? -1 : 1;
    const aPhys = a.physicalTotal ?? Infinity;
    const bPhys = b.physicalTotal ?? Infinity;
    if (aPhys !== bPhys) return aPhys - bPhys;
    return a.storeId.localeCompare(b.storeId);
  }

  function comparePhysicalBest(a, b) {
    const aPhys = a.physicalTotal ?? Infinity;
    const bPhys = b.physicalTotal ?? Infinity;
    if (aPhys !== bPhys) return aPhys - bPhys;
    if (a.supportsFreePickup !== b.supportsFreePickup) return a.supportsFreePickup ? -1 : 1;
    if (a.branchPinned !== b.branchPinned) return a.branchPinned ? -1 : 1;
    if (a.onlineTotal !== b.onlineTotal) return a.onlineTotal - b.onlineTotal;
    return a.storeId.localeCompare(b.storeId);
  }

  function evaluateBasket(basketText, payloadOrIndex, options) {
    const opts = options || {};
    const hassleInput = opts.hassleBufferBdt;
    const hassleBufferBdt = (hassleInput !== undefined && hassleInput !== null && hassleInput !== "" && Number.isFinite(Number(hassleInput)) && Number(hassleInput) >= 0)
      ? round2(Number(hassleInput))
      : DEFAULT_HASSLE_BUFFER_BDT;
    const skuOverrides = opts.skuOverrides && typeof opts.skuOverrides === "object" ? opts.skuOverrides : {};

    const index = getOrCreateDealsIndex(payloadOrIndex);
    const storesList = index.storesList;
    const parsedItems = parseBasketTextWithAliasIndex(basketText, index.aliasIndex);
    const watchlistItemsCount = parsedItems.filter((i) => i.watchlistId != null).length;
    const unlistedItemsCount = parsedItems.length - watchlistItemsCount;

    const stores = storesList.map((storeConfig) =>
      buildStoreResult(
        storeConfig,
        parsedItems,
        index.watchlistByStoreAndId,
        index.dealsByStore,
        index.summaryByStore,
        skuOverrides
      )
    );

    // Handle pure unlisted promo-only basket separately without corrupting regular-price totals.
    const isPromoOnlyBasket = watchlistItemsCount === 0 && unlistedItemsCount > 0;
    let maxCoverage = 0;
    let winner = null;

    if (parsedItems.length === 0) {
      // Nothing typed yet; keep default store order.
      return {
        parsedItems,
        watchlistItemsCount,
        unlistedItemsCount,
        hassleBufferBdt,
        winner: null,
        stores,
        maxCoverage: 0,
        isPromoOnlyBasket: false
      };
    }

    if (isPromoOnlyBasket) {
      stores.sort((a, b) => {
        if (b.promoOnlyItems.length !== a.promoOnlyItems.length) {
          return b.promoOnlyItems.length - a.promoOnlyItems.length;
        }
        if (a.promoOnlySubtotal !== b.promoOnlySubtotal) {
          return a.promoOnlySubtotal - b.promoOnlySubtotal;
        }
        return a.storeId.localeCompare(b.storeId);
      });
      maxCoverage = stores[0] ? stores[0].promoOnlyItems.length : 0;
      if (maxCoverage > 0) {
        const topStore = stores[0];
        winner = {
          storeId: topStore.storeId,
          displayName: topStore.displayName,
          shopUrl: topStore.shopUrl,
          onlineOnly: topStore.onlineOnly,
          mode: "online",
          headline: `Promo-only match at ${topStore.displayName}`,
          cashTotal: topStore.promoOnlySubtotal,
          matchedSubtotal: 0,
          promoOnlySubtotal: topStore.promoOnlySubtotal,
          fee: 0,
          feeLabel: "Promo-only estimate",
          physicalLabel: topStore.physicalLabel,
          supportsFreePickup: topStore.supportsFreePickup,
          branchPinned: topStore.branchPinned,
          branchWarning: topStore.branchWarning,
          deliveryNote: PROMO_ONLY_TAG,
          coverageMatched: topStore.promoOnlyItems.length,
          coverageTotal: unlistedItemsCount,
          missingItems: topStore.missingUnlistedItems,
          savingsVsRunnerUp: 0,
          runnerUpStoreId: null,
          runnerUpStoreName: null,
          isSoleCompleteStore: true,
          isPromoOnly: true,
          physicalCashSavings: 0,
          bestOnlineStoreId: topStore.storeId,
          bestOnlineStoreName: topStore.displayName,
          bestOnlineTotal: topStore.promoOnlySubtotal,
          savingsVsBestOnline: 0
        };
      }
      return {
        parsedItems,
        watchlistItemsCount,
        unlistedItemsCount,
        hassleBufferBdt,
        winner,
        stores,
        maxCoverage,
        isPromoOnlyBasket: true
      };
    }

    // Standard coverage-first ranking across watchlist items.
    maxCoverage = stores.reduce((m, s) => Math.max(m, s.matchedWatchlistCount), 0);

    if (maxCoverage > 0) {
      const topTier = stores.filter((s) => s.matchedWatchlistCount === maxCoverage);
      const onlineSorted = [...topTier].sort(compareOnlineBest);
      const physicalCandidates = topTier.filter((s) => !s.onlineOnly && s.physicalTotal != null);
      const physicalSorted = [...physicalCandidates].sort(comparePhysicalBest);

      const bestOnline = onlineSorted[0];
      const bestPhysical = physicalSorted.length > 0 ? physicalSorted[0] : null;
      const physicalCashSavings = bestPhysical
        ? round2(bestOnline.onlineTotal - bestPhysical.physicalTotal)
        : 0;
      const pickPhysical = Boolean(bestPhysical) && physicalCashSavings >= hassleBufferBdt;

      const winStore = pickPhysical ? bestPhysical : bestOnline;
      const mode = pickPhysical ? "physical" : "online";
      const runnerUpList = pickPhysical ? physicalSorted : onlineSorted;
      const runnerUp = runnerUpList.length > 1 ? runnerUpList[1] : null;
      const cashTotal = pickPhysical ? winStore.physicalTotal : winStore.onlineTotal;
      const runnerUpTotal = runnerUp ? (pickPhysical ? runnerUp.physicalTotal : runnerUp.onlineTotal) : null;
      const savingsVsRunnerUp = runnerUp ? round2(runnerUpTotal - cashTotal) : 0;

      // Sort full active store list: coverage DESC, then best mode total (winner always #1).
      stores.sort((a, b) => {
        if (b.matchedWatchlistCount !== a.matchedWatchlistCount) {
          return b.matchedWatchlistCount - a.matchedWatchlistCount;
        }
        if (a.storeId === winStore.storeId) return -1;
        if (b.storeId === winStore.storeId) return 1;
        if (pickPhysical) {
          return comparePhysicalBest(a, b);
        }
        return compareOnlineBest(a, b);
      });

      const headline = pickPhysical
        ? `Trip to ${winStore.displayName}`
        : `Order Online from ${winStore.displayName}`;

      winner = {
        storeId: winStore.storeId,
        displayName: winStore.displayName,
        shopUrl: winStore.shopUrl,
        onlineOnly: winStore.onlineOnly,
        mode,
        headline,
        cashTotal,
        matchedSubtotal: winStore.matchedSubtotal,
        promoOnlySubtotal: winStore.promoOnlySubtotal,
        fee: pickPhysical ? winStore.physicalTripFee : winStore.delivery.fee,
        feeLabel: pickPhysical ? winStore.physicalLabel : "Online Delivery",
        physicalLabel: winStore.physicalLabel,
        supportsFreePickup: winStore.supportsFreePickup,
        branchPinned: winStore.branchPinned,
        branchWarning: winStore.branchWarning,
        deliveryNote: pickPhysical
          ? (winStore.supportsFreePickup
              ? `Order online for locked stock · Rickshaw RT ৳${formatNum(winStore.physicalTripFee)}`
              : `Rickshaw round trip ৳${formatNum(winStore.physicalTripFee)}`)
          : winStore.delivery.note,
        coverageMatched: winStore.matchedWatchlistCount,
        coverageTotal: winStore.totalWatchlistCount,
        missingItems: winStore.missingWatchlistItems,
        savingsVsRunnerUp,
        runnerUpStoreId: runnerUp ? runnerUp.storeId : null,
        runnerUpStoreName: runnerUp ? runnerUp.displayName : null,
        isSoleCompleteStore: topTier.length <= 1,
        isPromoOnly: false,
        physicalCashSavings,
        bestOnlineStoreId: bestOnline.storeId,
        bestOnlineStoreName: bestOnline.displayName,
        bestOnlineTotal: bestOnline.onlineTotal,
        savingsVsBestOnline: pickPhysical ? physicalCashSavings : 0
      };
    }

    return {
      parsedItems,
      watchlistItemsCount,
      unlistedItemsCount,
      hassleBufferBdt,
      winner,
      stores,
      maxCoverage,
      isPromoOnlyBasket: false
    };
  }

  return {
    DEFAULT_HASSLE_BUFFER_BDT,
    EXPIRY_DISCOUNT_THRESHOLD_PCT,
    PROMO_ONLY_TAG,
    BRANCH_WARNING_TEXT,
    WATCHLIST_CATALOG,
    DEFAULT_STORES,
    DEFAULT_SHOP_URLS,
    parseBasketText,
    resolveProductPack,
    computePackFit,
    selectBestWatchlistSku,
    matchUnlistedPromo,
    calculateDeliveryFee,
    createDealsIndex,
    evaluateBasket
  };
});
