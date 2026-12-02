-- RAG (base de conocimiento) con pgvector. Ejecutar una vez en Supabase > SQL Editor.
-- Despues, indexar los textos de rag/conocimiento/*.md llamando a GET /rag/ingestar (ver README).
-- Dimension 768: coincide con gemini-embedding-001 (outputDimensionality=768) y con text-embedding-3-small (dimensions=768).
-- Si cambias de proveedor de embeddings, hay que volver a indexar todo (los vectores no son comparables entre modelos).
-- Solo accede la API con la clave de servicio: RLS activado y SIN politicas => nadie mas puede leerla.
create extension if not exists vector;

create table if not exists public.conocimiento (
    id bigint generated always as identity primary key,
    fuente text not null,                 -- archivo de origen (p. ej. que_hacer.md)
    titulo text not null,                 -- encabezado «## » del que sale el fragmento
    contenido text not null,
    embedding vector(768) not null,
    unique (fuente, titulo)               -- la ingesta hace upsert por (fuente, titulo)
);
alter table public.conocimiento enable row level security;

-- Los k fragmentos mas cercanos a la pregunta (similitud = 1 - distancia coseno).
create or replace function public.buscar_conocimiento(query_embedding vector, match_count integer default 3)
returns table (titulo text, contenido text, similitud double precision)
language sql stable
as $$
  select titulo, contenido, 1 - (embedding <=> query_embedding) as similitud
  from conocimiento
  order by embedding <=> query_embedding
  limit match_count;
$$;
