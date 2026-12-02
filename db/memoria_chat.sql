-- Memoria de conversación del bot de Telegram, separada por chat (un usuario = un chat_id).
-- Ejecutar una vez en el SQL Editor de Supabase. El bot funciona igual si la tabla no existe (sin memoria).
-- Solo accede la API con la clave de servicio: RLS activado y SIN políticas => nadie más puede leerla.
create table if not exists public.memoria_chat (
    id bigserial primary key,
    chat_id text not null,
    rol text not null check (rol in ('usuario', 'bot')),
    texto text not null,
    tipo text not null default '',          -- riesgo | historico | retro (para entender preguntas de seguimiento)
    creado timestamptz not null default now()
);
create index if not exists memoria_chat_chat_creado on public.memoria_chat (chat_id, creado desc);
alter table public.memoria_chat enable row level security;
-- La API borra automáticamente lo de más de 7 días (retención indicada en el aviso de privacidad); el usuario puede borrar lo suyo con /olvidar en el bot.
