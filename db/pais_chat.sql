-- «Mi país» por chat de Telegram (un usuario = un chat_id), para preguntas como «¿cuál fue el último terremoto en mi país?».
-- Ejecutar una vez en el SQL Editor de Supabase. El bot funciona igual si la tabla no existe (vuelve a preguntar el país).
-- Solo accede la API con la clave de servicio: RLS activado y SIN políticas => nadie más puede leerla.
create table if not exists public.pais_chat (
    chat_id text primary key,
    pais text not null,                      -- clave de config/paises.json (p. ej. chile, italia)
    actualizado timestamptz not null default now()
);
alter table public.pais_chat enable row level security;
-- El usuario lo cambia con /pais y lo borra con /olvidar.
