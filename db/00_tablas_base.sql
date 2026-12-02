-- Tablas base del proyecto (ejecutar PRIMERO en Supabase > SQL Editor, antes de los demas scripts de db/).
-- Reproduce el esquema real del proyecto: `zonas_sismicas` (20 zonas vigiladas, la actualiza /vigilar) y
-- `alertas_usuario` (alertas por usuario). Las politicas RLS de ambas estan en db/seguridad_y_telegram.sql
-- y las columnas `multiplicador_riesgo`/`probabilidad_m65_7d` tambien en db/zonas_riesgo_hoy.sql (aqui ya van incluidas).

create table if not exists public.zonas_sismicas (
    id serial primary key,
    zona text not null unique,                   -- nombre exacto que reconoce el modelo (config/zonas_t3_historicas.json)
    lat_centro double precision not null,
    lon_centro double precision not null,
    tasa_historica_m65_7d double precision not null,   -- riesgo normal: P(M6.5+ en 7 dias) historica de la zona
    media_96h double precision not null,
    loc200_n96_con integer default 0,            -- sismos a <=200 km (M4.0+, 5-40 km) en las ultimas 96 h
    loc200_n96_sin45 integer default 0,          -- idem sin replicas (M4.5+)
    loc500_n96_con integer default 0,            -- sismos a <=500 km en las ultimas 96 h
    lat_n96_prof70_150 integer default 0,        -- sismos de profundidad intermedia (70-150 km) en cajas laterales
    actualizado_en timestamptz default now(),
    multiplicador_riesgo double precision,       -- riesgo hoy / riesgo normal
    probabilidad_m65_7d double precision         -- riesgo hoy
);

create table if not exists public.alertas_usuario (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    zona text not null references public.zonas_sismicas(zona) on delete cascade,
    umbral_multiplicador double precision not null default 2.0,   -- avisar cuando riesgo hoy / normal >= este valor
    telegram_chat_id text,
    creado_en timestamptz default now(),
    unique (user_id, zona)
);

-- Las 20 zonas vigiladas con su riesgo normal historico. /vigilar rellena el resto de columnas cada hora.
insert into public.zonas_sismicas (zona, lat_centro, lon_centro, tasa_historica_m65_7d, media_96h) values
    ('Alaska/Aleutianas', 56, -162.5, 0.02159, 1.82),
    ('Antillas/Caribe', 15, -63, 0.002399, 0.6),
    ('Chile Central/Sur', -35, -72.5, 0.014393, 1.08),
    ('Chile/Peru (Lima-Valpo)', -21, -73.5, 0.023989, 19.45),
    ('Costa O EEUU', 40.5, -121.5, 0.009596, 0.96),
    ('Filipinas Luzon', 16.5, 121.5, 0.004798, 4.72),
    ('Filipinas Mindanao', 7.5, 125, 0.019191, 5.11),
    ('Indonesia Banda/Timor', -8, 127.5, 0.019191, 5),
    ('Indonesia Sonda', -8, 110, 0.019877, 3.07),
    ('Japon NE', 39, 142.5, 0.014393, 3.59),
    ('Japon Nankai/Kyushu', 32.5, 134.5, 0, 4.03),
    ('Kamchatka/Kuriles', 50, 154.5, 0.020219, 3.1),
    ('Mediterraneo', 37.5, 32, 0.016792, 7.8),
    ('Mexico/Centroam', 16.5, -97, 0.02159, 1.84),
    ('PNG/Nueva Bretana', -5, 147, 0.034613, 3.48),
    ('Salomon/Vanuatu', -14.5, 163, 0.05072, 5.48),
    ('Sandwich del Sur', -58, -26, 0.020219, 3.71),
    ('Taiwan', 23.5, 121, 0.004798, 4.46),
    ('Tonga/Kermadec/NZ', -26.5, 180, 0.078478, 5.95),
    ('Venezuela/Caribe', 10.5, -66.5, 0.002399, 2.97)
on conflict (zona) do nothing;
