import { createInterface } from "node:readline";
import { add } from "./util.ts";
type Item = { id: string; qty: number };
const items = new Map<string, Item>();
const rl = createInterface({ input: process.stdin });
rl.on("line", (line: string) => {
  const req = JSON.parse(line) as Record<string, unknown>;
  items.set(String(req.id), { id: String(req.id), qty: add(1, 2) });
  console.log(JSON.stringify({ ok: true }));
});
