-- Corrección de seguridad (2026-12-02): un usuario no debe poder fijar `chat_id` al crear su vínculo con Telegram.
-- Sin esta restricción podía insertar el chat_id de OTRA persona y recibir/enviar avisos a su nombre.
-- Ahora `chat_id` solo lo escribe el servidor (con la clave de servicio) cuando el usuario pulsa «Iniciar» en el bot.
-- Ejecutar una vez en Supabase > SQL Editor. Es seguro repetirlo.
drop policy if exists "vinculo_insert_propio" on public.vinculos_telegram;
create policy "vinculo_insert_propio" on public.vinculos_telegram
    for insert with check (auth.uid() = user_id and chat_id is null);

-- La política de UPDATE existente (vinculo_update_propio) ya impide cambiar chat_id desde la web.
