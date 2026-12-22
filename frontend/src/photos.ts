/// <reference types="vite/client" />

// Only generate URLs for photos that exist. Missing photos keep the compact card.
const files = import.meta.glob<string>("./assets/dishes/*.{webp,jpg,jpeg,png}", {
  eager: true,
  query: "?url",
  import: "default",
})
const photos = new Map<string, string>([
  ["masala-dosa", "/dosa.jpg"],
  ["mysore-masala-dosa", "/dosa.jpg"],
  ["pav-bhaji", "/pav.jpg"],
])
for (const [path, url] of Object.entries(files)) {
  photos.set(path.split("/").pop()!.split(".")[0].toLowerCase(), url)
}

export function photo(name: string) {
  const base = name.replace(/ \((Combo|Large|Regular|Special)\)$/i, "")
  const slug = base.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/-$/, "")
  return photos.get(slug)
}
