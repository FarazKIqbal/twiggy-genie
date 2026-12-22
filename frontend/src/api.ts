export type Profile = {
  email: string | null
  city: string
  address: string
  diet: string
  allergens: string[]
  budget: number
  weekly_budget: number | null
}

export type Dish = {
  id: string
  name: string
  restaurant_id: string
  restaurant_name: string
  price: number
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  eta: number
  rating: number
}

export type Item = Dish & { quantity: number }
export type Cart = {
  items: Item[]
  total: number
  budget: number
  remaining: number
  version: number
  eta: number
  restaurant_name: string
  over_by: number
}
export type Order = Pick<Cart, "total" | "items" | "restaurant_name" | "eta"> & {
  id: string
  status: string
  created_at: string
}
export type Preview = { cart: Cart; confirmation_id: string; second_confirmation_id?: string }
export type Failure = {
  ok: false
  error: string
  message: string
  total?: number
  over_by?: number
  limit?: number
  warning?: string
}
export type ToolRecord = { type: "tool"; name: string; args: unknown; result: unknown }
export type Reply = {
  type: "done"
  cart: Cart
  dishes: Dish[]
  actions: { label: string; message: string }[]
  order: Order | null
  mode: string
}
type Event = ToolRecord | Reply | { type: "delta"; text: string } | { type: "error"; message: string }

export class Expired extends Error {}
async function request(path: string, body?: unknown, token?: string, method = body ? "POST" : "GET") {
  const response = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", ...(token && { Authorization: "Bearer " + token }) },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(90000),
  })
  if (!response.ok) {
    if (token && response.status === 401) throw new Expired("Session expired. Please sign in again.")
    const data = await response.json().catch(() => ({}))
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : (data.detail?.[0]?.msg ?? data.message ?? "Request failed. Please try again."),
    )
  }
  return response
}

export async function api<T>(path: string, body?: unknown, token?: string, method?: string): Promise<T> {
  return (await request(path, body, token, method)).json()
}
export function tool<T>(token: string, name: string, args: unknown = {}) {
  return api<(T & { ok: true }) | Failure>("tools/" + name, args, token)
}

export async function stream(token: string, message: string, onEvent: (event: Event) => void, toolCall?: unknown) {
  const response = await request("chat", { message, tool_call: toolCall }, token)
  if (!response.body) throw new Error("No response received.")
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ""
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += value ?? ""
      const lines = buffer.split("\n")
      buffer = done ? "" : lines.pop()!
      for (const line of lines) {
        if (!line.trim()) continue
        const event: Event = JSON.parse(line)
        if (event.type === "error") throw new Error(event.message)
        onEvent(event)
        if (event.type === "done") return
      }
      if (done) throw new Error("The reply was interrupted.")
    }
  } finally {
    await reader.cancel().catch(() => {})
  }
}
