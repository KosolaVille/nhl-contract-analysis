export function Status({ loading, error }: { loading: boolean; error?: Error }) {
  if (loading) return <p className="muted">Loading…</p>;
  if (error) return <p className="error">Could not load data ({error.message}).</p>;
  return null;
}
