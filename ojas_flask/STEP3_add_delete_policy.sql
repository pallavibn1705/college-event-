-- ═══════════════════════════════════════════════════════════
--  OJAS FEST — RLS PATCH: Add DELETE policies
--  Run this in Supabase → SQL Editor if delete isn't working
-- ═══════════════════════════════════════════════════════════

-- Allow delete on events
CREATE POLICY "Allow delete" ON events        FOR DELETE USING (true);

-- Allow delete on results  
CREATE POLICY "Allow delete" ON results       FOR DELETE USING (true);

-- Allow delete on participation
CREATE POLICY "Allow delete" ON participation FOR DELETE USING (true);
