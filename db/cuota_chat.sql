-- Cupo de preguntas con IA por chat de Telegram (ver api/cuotas.py).
-- Cada chat empieza con 10 preguntas con IA en total; al agotarlas pide 10 más y el admin las aprueba por Telegram.
-- Ejecutar una vez en Supabase > SQL Editor. Sin la tabla el bot usa un respaldo en memoria (se pierde al reiniciar).
-- Solo accede la API con la clave de servicio: RLS activado y SIN políticas => nadie más puede leerla.
create table if not exists public.cuota_chat (
    chat_id text primary key,
    nombre text,                                        -- nombre de Telegram, para que el admin sepa quién pide
    usadas integer not null default 0,
    concedidas integer not null default 10,
    solicitud_pendiente boolean not null default false,
    solicitado_en timestamptz,
    creado timestamptz not null default now(),
    actualizado timestamptz not null default now()
);
alter table public.cuota_chat enable row level security;
-- /olvidar NO borra este cupo (si lo borrara, bastaría escribirlo para recuperar las 10 preguntas).
