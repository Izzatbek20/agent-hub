// Emoji ro'yxatini (emojibase-data) public/ ga ko'chiradi — tanlash oynasi uni hub'ning o'zidan oladi (internetsiz).
import { copyFileSync, mkdirSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const root = join(dirname(fileURLToPath(import.meta.url)), "..")
const out = join(root, "public", "emojibase", "en")
mkdirSync(out, { recursive: true })
for (const f of ["data.json", "messages.json"]) copyFileSync(join(root, "node_modules", "emojibase-data", "en", f), join(out, f))
