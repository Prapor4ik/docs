/*
 * INFINI — данные магазина.
 * Здесь меняются цены, наличие, названия и контакты. Больше ничего трогать не нужно.
 *
 * ВАЖНО: цены ниже — ориентировочные (временные), их нужно заменить на свои.
 * Наличие (stock) взято из количеств в заказе поставщику. Когда товар приедет —
 * поправьте цифры. 0 = «Под заказ».
 */
window.INFINI = {
  // Валюта на сайте. Поменяйте символ, если нужна другая: "₽", "$", "сом" ...
  currency: { symbol: "₸", after: true },

  // Куда уходит заказ из корзины. Номер — только цифры, с кодом страны,
  // например "77001234567". Если пусто — WhatsApp предложит выбрать контакт.
  contacts: { whatsapp: "" },

  platings: {
    rhodium: { label: "Серебристый родий", note: "родиевое покрытие серебристого цвета" },
    gold: { label: "Золотой родий", note: "родиевое покрытие золотого цвета" }
  },

  categories: { earrings: "Серьги", necklaces: "Колье" },

  /*
   * Поля изделия:
   *  category      earrings | necklaces
   *  type          подпись над названием
   *  name, tagline название и короткая фраза
   *  weight        вес в граммах (серьги — вес пары)
   *  size          размер текстом (необязательно)
   *  chain         длина цепочки (для колье)
   *  image         фото
   *  photoPlating  какое покрытие показано на фото (rhodium | gold)
   *  images        свои фото под покрытия, например { gold: "img/products/p04-gold.jpg" }
   *                (необязательно; если нет — показывается общее фото с подписью «На фото — …»)
   *  price         цена по покрытиям
   *  stock         сколько штук в наличии по покрытиям (0 = под заказ)
   *  labels        свои названия покрытий, например { gold: "Золотой родий 14K" } (необязательно)
   */
  products: [
    {
      id: 1, category: "earrings", type: "Серьги-пусеты",
      name: "Рассвет", tagline: "Первый свет нового дня.",
      weight: 1.9, size: "8,5 × 6,3 мм",
      image: "img/products/p01.webp", photoPlating: "gold",
      price: { rhodium: 9000, gold: 9000 }, stock: { rhodium: 1, gold: 3 }
    },
    {
      id: 2, category: "earrings", type: "Серьги-кольца",
      name: "Капля", tagline: "Один миг, который хочется сохранить.",
      weight: 3.8, size: "внутренний диаметр 10 мм",
      image: "img/products/p02.webp", photoPlating: "gold",
      price: { rhodium: 13500, gold: 13500 }, stock: { rhodium: 4, gold: 2 }
    },
    {
      id: 3, category: "earrings", type: "Серьги-подвески",
      name: "Звезда", tagline: "Свет, который ведёт вперёд.",
      weight: 1.4, size: "длина 21,8 мм",
      image: "img/products/p03.webp", photoPlating: "gold",
      price: { rhodium: 7500, gold: 7500 }, stock: { rhodium: 3, gold: 3 }
    },
    {
      id: 4, category: "earrings", type: "Серьги-подвески",
      name: "Русалка", tagline: "Море живёт внутри тебя.",
      weight: 1.8,
      image: "img/products/p04.webp", photoPlating: "rhodium",
      price: { rhodium: 10000, gold: 10000 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 5, category: "earrings", type: "Серьги",
      name: "Бабочка", tagline: "Лёгкость — это тоже выбор.",
      weight: 1.5,
      image: "img/products/p05.webp", photoPlating: "rhodium",
      price: { rhodium: 8000, gold: 8000 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 6, category: "earrings", type: "Серьги-пусеты",
      name: "Гинкго", tagline: "Сила, которая живёт веками.",
      weight: 1.6,
      image: "img/products/p06.webp", photoPlating: "gold",
      price: { rhodium: 8000, gold: 8000 }, stock: { rhodium: 0, gold: 6 }
    },
    {
      id: 7, category: "earrings", type: "Серьги-подвески",
      name: "Жемчужина", tagline: "Тихая роскошь без лишних слов.",
      weight: 2.1,
      image: "img/products/p07.webp", photoPlating: "rhodium",
      price: { rhodium: 10500, gold: 10500 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 8, category: "earrings", type: "Серьги-подвески",
      name: "Ажур", tagline: "Тепло, сплетённое из узоров.",
      weight: 2.9,
      image: "img/products/p08.webp", photoPlating: "rhodium",
      price: { rhodium: 11000, gold: 11000 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 9, category: "earrings", type: "Серьги-кольца",
      name: "Круг", tagline: "У круга нет ни начала, ни конца.",
      weight: 2.2, size: "ширина 12,4 мм, толщина 4,5 мм",
      image: "img/products/p09.webp", photoPlating: "gold",
      price: { rhodium: 9000, gold: 9000 }, stock: { rhodium: 3, gold: 3 }
    },
    {
      id: 10, category: "necklaces", type: "Колье с подвеской",
      name: "Замок", tagline: "Храни самое важное.",
      weight: 3.1, size: "подвеска 19,9 × 12,9 мм", chain: "42 + 3 см",
      image: "img/products/p10.webp", photoPlating: "rhodium",
      price: { rhodium: 12500, gold: 12500 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 11, category: "necklaces", type: "Колье с подвеской",
      name: "Небо", tagline: "Спокойствие, которое всегда с тобой.",
      weight: 3.2, chain: "42 + 3 см",
      image: "img/products/p11.webp", photoPlating: "rhodium",
      price: { rhodium: 13500, gold: 13500 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 12, category: "necklaces", type: "Колье с подвеской",
      name: "Эхо", tagline: "Чувства, которые возвращаются.",
      weight: 3.8, size: "подвеска 20,5 × 20,1 мм", chain: "42 + 3 см",
      image: "img/products/p12.webp", photoPlating: "rhodium",
      price: { rhodium: 15500, gold: 15500 }, stock: { rhodium: 6, gold: 0 }
    },
    {
      id: 13, category: "necklaces", type: "Колье",
      name: "Сфера", tagline: "Идеальная форма — простота.",
      weight: 1.5, chain: "42 + 3 см",
      image: "img/products/p13.webp", photoPlating: "gold",
      price: { rhodium: 8500, gold: 8500 }, stock: { rhodium: 0, gold: 6 }
    }
  ]
};
