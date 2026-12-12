// Minimal ULID (Crockford base32: 10 chars time + 16 chars random) for mock event ids.
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
let lastTime = -1;
let lastRandom: number[] = [];

export function ulid(time: number = Date.now()): string {
  let t = "";
  let n = time;
  for (let i = 0; i < 10; i++) {
    t = ALPHABET[n % 32] + t;
    n = Math.floor(n / 32);
  }
  let rand: number[];
  if (time === lastTime) {
    rand = [...lastRandom];
    for (let i = 15; i >= 0; i--) {
      if (rand[i] < 31) { rand[i]++; break; }
      rand[i] = 0;
    }
  } else {
    rand = Array.from({ length: 16 }, () => Math.floor(Math.random() * 32));
  }
  lastTime = time;
  lastRandom = rand;
  return t + rand.map((r) => ALPHABET[r]).join("");
}
