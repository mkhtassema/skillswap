"""Demo meeting places in Almaty (KBTU campus and popular city spots), in English / Russian / Kazakh.
Coordinates are approximate: fine-tune them in the admin panel (Places).
Used by `seed_demo` and by migration 0003 (to translate places already in a database)."""

DEMO_PLACES = [
    {"lat": 43.2556, "lng": 76.9292, "text": {
        "name": ('KBTU Library lobby', 'Холл библиотеки КБТУ', 'ҚБТУ кітапханасының фойесі'),
        "address": ('Tole bi st. 59, Almaty', 'ул. Толе би, 59, Алматы', 'Төле би көшесі, 59, Алматы'),
        "description": ('Quiet place for one-to-one lessons', 'Тихое место для занятий один на один', 'Жеке сабақтарға арналған тыныш орын'),
    }},
    {"lat": 43.2558, "lng": 76.9295, "text": {
        "name": ('KBTU main hall', 'Главный холл КБТУ', 'ҚБТУ бас холлы'),
        "address": ('Tole bi st. 59, Almaty', 'ул. Толе би, 59, Алматы', 'Төле би көшесі, 59, Алматы'),
        "description": ('Easy to find, next to the entrance', 'Легко найти, рядом со входом', 'Табу оңай, кіреберіс жанында'),
    }},
    {"lat": 43.2554, "lng": 76.9289, "text": {
        "name": ('KBTU student cafeteria', 'Студенческая столовая КБТУ', 'ҚБТУ студенттік асханасы'),
        "address": ('Tole bi st. 59, Almaty', 'ул. Толе би, 59, Алматы', 'Төле би көшесі, 59, Алматы'),
        "description": ('Relaxed place for language and music lessons', 'Спокойное место для языков и музыки', 'Тіл мен музыка сабақтарына ыңғайлы орын'),
    }},
    {"lat": 43.2382, "lng": 76.9457, "text": {
        "name": ('Republic Square', 'Площадь Республики', 'Республика алаңы'),
        "address": ('Republic Square, Almaty', 'Площадь Республики, Алматы', 'Республика алаңы, Алматы'),
        "description": ('Central open-air meeting point', 'Центральное место встреч под открытым небом', 'Ашық аспан астындағы орталық кездесу орны'),
    }},
    {"lat": 43.2597, "lng": 76.9547, "text": {
        "name": ('Panfilov Park', 'Парк 28 панфиловцев', '28 панфиловшылар саябағы'),
        "address": ('Panfilov Park, Almaty', 'Парк 28 панфиловцев, Алматы', '28 панфиловшылар саябағы, Алматы'),
        "description": ('Quiet benches and cafés nearby', 'Тихие скамейки, рядом есть кафе', 'Тыныш орындықтар, жанында кафелер бар'),
    }},
    {"lat": 43.2231, "lng": 76.929, "text": {
        "name": ('Al-Farabi KazNU', 'КазНУ им. аль-Фараби', 'Әл-Фараби атындағы ҚазҰУ'),
        "address": ('Al-Farabi ave. 71, Almaty', 'просп. аль-Фараби, 71, Алматы', 'Әл-Фараби даңғылы, 71, Алматы'),
        "description": ('Student centre, good for group study', 'Студенческий центр, удобно для групповых занятий', 'Студенттер орталығы, топпен оқуға ыңғайлы'),
    }},
    {"lat": 43.2467, "lng": 76.9578, "text": {
        "name": ('Gorky Park', 'Парк им. Горького', 'Горький атындағы саябақ'),
        "address": ('Gorky Park, Almaty', 'Парк им. Горького, Алматы', 'Горький атындағы саябақ, Алматы'),
        "description": ('Open-air spot for workshops and sports lessons', 'Место на воздухе для мастер-классов и спорта', 'Шеберханалар мен спорт сабақтарына арналған ашық орын'),
    }},
]
