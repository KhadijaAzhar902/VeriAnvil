import Landing from "@/components/Landing";
import { DEMO } from "@/lib/demo";
import Dashboard from "./overview/page";

// The local platform opens on its dashboard; the public demo opens on an introduction.
export default function Home() {
  return DEMO ? <Landing /> : <Dashboard />;
}
