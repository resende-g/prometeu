import { Flame } from "lucide-react";

export default function App() {
  return (
    <main style={{ padding: "var(--space-4)" }}>
      <section className="glass" style={{ padding: "var(--space-4)", maxWidth: 480 }}>
        <h1>
          <Flame aria-hidden="true" /> Prometeu
        </h1>
        <p>Interface local. O grafo chega nas próximas etapas.</p>
      </section>
    </main>
  );
}
