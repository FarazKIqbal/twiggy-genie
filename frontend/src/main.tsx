import { useEffect, useRef, useState, type ReactNode } from "react"
import { createRoot } from "react-dom/client"
import { Account, Credits, demo, type AccountMode } from "./Account"
import {
  api,
  Expired,
  stream,
  tool,
  type Cart,
  type Dish,
  type Order,
  type Preview,
  type Profile,
  type Reply,
  type ToolRecord,
} from "./api"
import { CartPanel, Card, dosa, Preferences, price, Summary, Welcome } from "./Food"
import { Icon, Logo } from "./icons"
import "./styles.css"
import "./app.css"

type Session = { token: string; profile: Profile; cart: Cart }
type Turn = { message: string; text: string; reply?: Reply }
type Panel =
  | AccountMode
  | "Your orders"
  | "Tool calls"
  | "About & credits"
  | "Your cart"
  | "Menu details"
  | "Review your order"
  | "Confirm large order"
  | "Over budget"
  | "Switch restaurants?"
  | "Order placed"
  | "Cancel order?"
type Prompt = { text: string; label: string; run: () => Promise<void> }

function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="dialogTitle"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <div className="between">
        <h2 id="dialogTitle">{title}</h2>
        <button className="square" onClick={close} aria-label="Close">
          <Icon name="close" />
        </button>
      </div>
      {children}
    </dialog>
  )
}

async function getCart(token: string) {
  const data = await tool<{ cart: Cart }>(token, "view_cart")
  if (!data.ok) throw new Error(data.message)
  return data.cart
}

const sessionKey = "twiggy-session"
const fallbackReasons: Record<string, string> = {
  rate_limit: "Groq rate limit reached",
  cooldown: "Waiting for Groq quota to reset",
  timeout: "Groq timed out",
  network_error: "Could not reach Groq",
  http_error: "Groq returned an error",
  invalid_response: "Invalid tool response",
  rejected: "Tool proposal failed validation",
}
function App() {
  const [session, setSession] = useState<Session>()
  const [panel, setPanel] = useState<Panel>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [draft, setDraft] = useState("")
  const [history, setHistory] = useState<Turn[]>([])
  const [calls, setCalls] = useState<ToolRecord[]>([])
  const [orders, setOrders] = useState<Order[]>([])
  const [preview, setPreview] = useState<Preview>()
  const [prompt, setPrompt] = useState<Prompt>()
  const [placed, setPlaced] = useState<Order>()
  const last = history.at(-1)
  const { profile, cart, token = "" } = session ?? {}
  const tail = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const saved = sessionStorage.getItem(sessionKey)
    if (saved) void run(() => login(saved))
  }, [])
  useEffect(() => {
    if (last) tail.current?.scrollIntoView({ block: "nearest" })
  }, [last])

  function open(next?: Panel) {
    setError("")
    setPanel(next)
  }
  function logout() {
    sessionStorage.removeItem(sessionKey)
    setSession(undefined)
    setDraft("")
    setHistory([])
    setOrders([])
    setPlaced(undefined)
    setCalls([])
    setPrompt(undefined)
    setPreview(undefined)
    open()
  }
  async function run(work: () => Promise<unknown>) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      await work()
    } catch (err) {
      if (err instanceof Expired) logout()
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.")
    } finally {
      setBusy(false)
    }
  }
  async function login(token: string) {
    const [profile, cart] = await Promise.all([
      api<Profile>("profile", undefined, token),
      getCart(token),
    ])
    sessionStorage.setItem(sessionKey, token)
    const next = { token, profile, cart }
    setSession(next)
    open()
    return next
  }
  async function signupOrLogin(body: unknown) {
    if (panel === "Food preferences") {
      await api("profile", body, token, "PATCH")
      setHistory([])
      await login(token)
    } else {
      const auth = await api<{ token: string }>(panel === "Create account" ? "signup" : "login", body)
      await login(auth.token)
    }
  }
  function sync(cart: Cart) {
    setSession((old) => old && { ...old, cart })
  }
  function invalidateActions() {
    setHistory((turns) => turns.map((t) => (t.reply ? { ...t, reply: { ...t.reply, actions: [] } } : t)))
  }
  function send(message: string) {
    if (!message.trim()) return
    void run(async () => {
      const active = session ?? (await login((await api<{ token: string }>("eval/token", demo)).token))
      open()
      if (message === draft) setDraft("")
      const turn: Turn = { message, text: "" }
      setHistory((old) => [...old, turn])
      const update = (change: Partial<Turn>) =>
        setHistory((old) => [...old.slice(0, -1), { ...old.at(-1)!, ...change }])
      let text = ""
      try {
        await stream(active.token, message.trim(), (event) => {
          if (event.type === "tool") setCalls((old) => [...old, event])
          if (event.type === "delta") {
            text += event.text
            update({ text })
          }
          if (event.type === "done") {
            sync(event.cart)
            update({ reply: event })
          }
        })
      } catch (err) {
        if (err instanceof Expired) throw err
        update({ text: "I lost the reply. Check your cart and orders before trying again." })
        sync(await getCart(active.token))
        throw err
      }
    })
  }
  function ask(panel: Panel, text: string, label: string, run: () => Promise<void>) {
    setPrompt({ text, label, run })
    open(panel)
  }
  async function edit(d: Dish, quantity: number, replace = false, allow = false) {
    if (cart?.items.length && d.restaurant_id !== cart.items[0].restaurant_id && !replace) {
      ask(
        "Switch restaurants?",
        "Replace your cart with " + quantity + " × " + d.name + " from " + d.restaurant_name + "?",
        "Replace cart",
        () => edit(d, quantity, true),
      )
      return
    }
    const data = await tool<{ cart: Cart }>(token, "add_to_cart", {
      dish_id: d.id,
      quantity,
      replace,
      allow_over_budget: allow,
    })
    if (!data.ok) {
      if (data.over_by && data.total) {
        ask("Over budget", data.message, "Allow " + price(data.total) + " this time", () =>
          edit(d, quantity, replace, true),
        )
        return
      }
      throw new Error(data.message)
    }
    invalidateActions()
    sync(data.cart)
    if (panel !== "Your cart") open()
  }
  async function review(allow = false) {
    const data = await tool<Preview>(token, "preview_order", { allow_over_budget: allow })
    if (!data.ok) {
      if (data.over_by && data.total) {
        ask("Over budget", data.message, "Approve and review " + price(data.total), () => review(true))
        return
      }
      throw new Error(data.message)
    }
    sync(data.cart)
    invalidateActions()
    setPreview(data)
    open("Review your order")
  }
  async function place(p: Preview) {
    const data = await tool<
      { order: Order } | { requires_second_confirmation: true; second_confirmation_id: string }
    >(token, "place_order", {
      confirmation_id: p.confirmation_id,
      second_confirmation_id: p.second_confirmation_id,
    })
    if (!data.ok) {
      open()
      sync(await getCart(token))
      throw new Error(data.message)
    }
    if ("requires_second_confirmation" in data) {
      setPreview({ ...p, second_confirmation_id: data.second_confirmation_id })
      open("Confirm large order")
      return
    }
    setPlaced(data.order)
    open("Order placed")
    sync(await getCart(token))
  }
  async function showOrders() {
    const data = await api<{ orders: Order[] }>("orders", undefined, token)
    setOrders(data.orders)
    open("Your orders")
  }
  async function orderAction(id: string, cancel = false) {
    const data = await tool<{ order: Order }>(token, cancel ? "cancel_order" : "track_order", {
      order_id: id,
    })
    if (!data.ok) throw new Error(data.message)
    setOrders((old) => old.map((o) => (o.id === id ? data.order : o)))
    open("Your orders")
    if (cancel) sync(await getCart(token))
  }
  const settings = () => open("Food preferences")
  const orderButton = (
    <button className="quiet" disabled={busy} aria-label="Orders" onClick={() => run(showOrders)}>
      <Icon name="bag" />
      <span className="wide">Orders</span>
    </button>
  )
  const cartView = cart && profile && (
    <CartPanel
      cart={cart}
      profile={profile}
      review={() => run(() => review())}
      settings={settings}
      busy={busy}
      edit={(item, n) => {
        if (cart.items.length === 1 && item.quantity === 1 && n === 2) {
          send("Do kar do, budget same hai")
        } else void run(() => edit(item, n))
      }}
    />
  )
  const alert = error && (
    <p role="alert" className="over">
      {error}
    </p>
  )
  const latest = last?.reply
  const dishes = latest?.dishes ?? []
  const menu = dishes.length ? dishes : (cart?.items ?? [])
  const canDouble =
    cart?.items.length === 1 &&
    cart.items[0].quantity === 1 &&
    (!latest?.actions.length || latest.actions.some((a) => a.message.startsWith("Confirm ₹")))
  function addAction(d: Dish) {
    const action = latest?.actions.find((a) => a.message.endsWith(" " + d.id))
    if (action) return () => send(action.message)
    // A restaurant switch or a swap requires clicking its explicit chat action.
    if (latest?.actions.length) return undefined
    return () => run(() => edit(d, 1))
  }
  return (
    <>
      <header>
        <div className="wrap between">
          <div className="word">
            <Logo />
            Twiggy Genie
          </div>
          <nav className="join">
            {profile ? (
              <>
                {orderButton}
                <button className="location" disabled={busy} onClick={settings}>
                  <Icon name="pin" />
                  {profile.city}
                </button>
                <button
                  disabled={busy}
                  aria-label="Food preferences"
                  className="profile"
                  onClick={settings}
                >
                  {profile.email?.[0]?.toUpperCase() || "G"}
                </button>
              </>
            ) : (
              <>
                <button className="quiet" disabled={busy} onClick={() => open("Log in")}>
                  Log in
                </button>
                <button className="ghost" disabled={busy} onClick={() => open("Create account")}>
                  Sign up
                </button>
              </>
            )}
          </nav>
        </div>
      </header>
      <main className="wrap layout">
        <section>
          <div className="between chatHead">
            <h1>Chat with Genie</h1>
            {!!calls.length && (
              <button className="trace" onClick={() => open("Tool calls")}>
                <Icon name="trace" />
                {calls.length} tool call{calls.length === 1 ? "" : "s"}
                <Icon name="down" />
              </button>
            )}
          </div>
          {!last && (
            <Welcome guest={!session} busy={busy} send={send} budget={cart?.budget ?? demo.budget} />
          )}
          {history.map((t, index) => (
            <div className="turn" key={index}>
              <div className="you">{t.message}</div>
              <div className="reply">
                <Logo />
                <p aria-live="polite">{t.text || "Checking the menu…"}</p>
              </div>
            </div>
          ))}
          {dishes.map((d) => (
            <Card
              key={d.id}
              dish={d}
              busy={busy}
              inCart={!!cart?.items.some((i) => i.id === d.id)}
              add={addAction(d)}
            />
          ))}
          {last && (
            <div className="actions">
              {latest?.actions.map((a) => (
                <button key={a.message} className="chip" disabled={busy} onClick={() => send(a.message)}>
                  {a.label}
                </button>
              ))}
              {canDouble && (
                <button
                  disabled={busy}
                  className="chip"
                  onClick={() => send("Do kar do, budget same hai")}
                >
                  <Icon name="plus" />
                  Make it two
                </button>
              )}
              {!!menu.length && (
                <button className="chip" onClick={() => open("Menu details")}>
                  <Icon name="info" />
                  Allergens
                </button>
              )}
              {latest?.order && orderButton}
            </div>
          )}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              send(draft)
            }}
          >
            <input
              aria-label="Message Genie"
              maxLength={1500}
              placeholder={
                cart?.items.length
                  ? "Ask Genie to change your order…"
                  : session
                    ? "Ask in English or Hinglish…"
                    : "Ask Genie in demo mode…"
              }
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              autoComplete="off"
            />
            <button className="send" disabled={busy} aria-label="Send message">
              <Icon name="send" />
            </button>
          </form>
          <Preferences profile={profile ?? demo} />
          <p className="meta">Food requests may be processed by Groq. Keep personal details out of chat.</p>
          {!panel && alert}
          <div ref={tail} />
        </section>
        {session ? (
          <aside className="deskcart">{cartView}</aside>
        ) : (
          <aside className="cart intro">
            <div className="line">
              <Logo />
              <h2>Try the demo</h2>
            </div>
            <p>Start with one dosa. Then ask “Do kar do, budget same hai” to see what fits.</p>
            <div className="delivery">
              <div className="between">
                <span className="line">
                  <Icon name="pin" />
                  Deliver to
                </span>
                <strong>Bengaluru</strong>
              </div>
              <div className="between">
                <span className="line">
                  <Icon name="leaf" />
                  Diet
                </span>
                <strong>Vegetarian</strong>
              </div>
              <div className="between">
                <span className="line">
                  <Icon name="shield" />
                  Avoid
                </span>
                <strong>Peanuts</strong>
              </div>
            </div>
            <div className="between total">
              Order budget<strong className="money">₹300</strong>
            </div>
            <button className="solid full" disabled={busy} onClick={() => send(dosa)}>
              {busy ? "Connecting…" : "Try demo"}
              <Icon name="arrow" />
            </button>
            <div className="line assurance">
              <Icon name="shield" />
              No account or payment required
            </div>
          </aside>
        )}
      </main>
      <footer>
        Simulated orders · No real deliveries ·{" "}
        <button onClick={() => open("About & credits")}>About & credits</button>
      </footer>
      {cart && (
        <div className="dock">
          <strong>{price(cart.total)}</strong>
          <button className="solid" onClick={() => open("Your cart")}>
            <Icon name="bag" />
            View cart
          </button>
        </div>
      )}
      {panel && (
        <Modal
          key={panel}
          title={panel}
          close={() => {
            if (!busy) open()
          }}
        >
          {panel === "About & credits" && <Credits />}
          {(panel === "Log in" || panel === "Create account" || panel === "Food preferences") && (
            <Account
              mode={panel}
              busy={busy}
              profile={profile}
              logout={logout}
              submit={(body) => run(() => signupOrLogin(body))}
              change={open}
            />
          )}
          {panel === "Your cart" && cartView}
          {panel === "Tool calls" && (
            <>
              {latest && <p className="meta">Genie · {latest.mode}</p>}
              {latest?.mode === "fallback" && latest.groq_status && fallbackReasons[latest.groq_status] && (
                <p className="meta">{fallbackReasons[latest.groq_status]}. Used local menu matching.</p>
              )}
              {calls.map((c, i) => (
                <details key={i} className="lineItem">
                  <summary>
                    {i + 1}. {c.name}
                  </summary>
                  <pre>{JSON.stringify({ args: c.args, result: c.result }, null, 2)}</pre>
                </details>
              ))}
            </>
          )}
          {panel === "Menu details" && (
            <>
              {menu.map((d) => (
                <div className="lineItem" key={d.id}>
                  <h3>{d.name}</h3>
                  <p>
                    {d.restaurant_name} · {d.id} · Spice {d.spice_level}/5
                  </p>
                  {d.allergens.join(", ") || "No allergens listed"}
                </div>
              ))}
              <p className="meta">
                Only listed allergens are available. Cross-contact information is unavailable.
              </p>
            </>
          )}
          {panel === "Your orders" && (
            <>
              {!orders.length && <p>You haven’t placed an order yet.</p>}
              {orders.map((o) => (
                <article className="lineItem" key={o.id}>
                  <div className="between">
                    <strong>{o.id}</strong>
                    <span className="stamp">{o.status.replaceAll("_", " ")}</span>
                  </div>
                  <small>{new Date(o.created_at).toLocaleString("en-IN")}</small>
                  <Summary data={o} />
                  {!["DELIVERED", "CANCELLED", "CANCELED"].includes(o.status) && (
                    <div className="between">
                      <button
                        className="ghost"
                        disabled={busy}
                        onClick={() => run(() => orderAction(o.id))}
                      >
                        <Icon name="reset" />
                        Track order
                      </button>
                      {["PLACED", "ACCEPTED"].includes(o.status) && (
                        <button
                          className="quiet"
                          disabled={busy}
                          onClick={() =>
                            ask(
                              "Cancel order?",
                              "Cancel " + o.id + " from " + o.restaurant_name + "?",
                              "Cancel order",
                              () => orderAction(o.id, true),
                            )
                          }
                        >
                          Cancel order
                        </button>
                      )}
                    </div>
                  )}
                </article>
              ))}
            </>
          )}
          {panel === "Order placed" && placed && (
            <>
              <p>
                {placed.id} · {placed.status}
              </p>
              <Summary data={placed} />
              <button className="solid full" disabled={busy} onClick={() => run(showOrders)}>
                View orders
              </button>
            </>
          )}
          {preview && (panel === "Review your order" || panel === "Confirm large order") && (
            <>
              {preview.second_confirmation_id && (
                <p className="over">This order exceeds ₹2,000. Please confirm the total again.</p>
              )}
              <Summary data={preview.cart} />
              <p>{[profile?.address, profile?.city].filter(Boolean).join(" · ")}</p>
              <small>Simulation only. No payment or delivery.</small>
              <button className="solid full" disabled={busy} onClick={() => run(() => place(preview))}>
                {preview.second_confirmation_id
                  ? "Confirm again"
                  : preview.cart.total > 2000
                    ? "Confirm"
                    : "Yes, place order ·"}{" "}
                {price(preview.cart.total)}
              </button>
              <button className="ghost full" disabled={busy} onClick={() => open()}>
                Back to cart
              </button>
            </>
          )}
          {prompt &&
            (panel === "Over budget" ||
              panel === "Switch restaurants?" ||
              panel === "Cancel order?") && (
              <>
                <p>{prompt.text}</p>
                <button className="solid full" disabled={busy} onClick={() => run(prompt.run)}>
                  {prompt.label}
                </button>
                <button className="ghost full" disabled={busy} onClick={() => open()}>
                  {panel === "Cancel order?" ? "Keep order" : "Keep current cart"}
                </button>
              </>
            )}
          {alert}
        </Modal>
      )}
    </>
  )
}

createRoot(document.getElementById("root")!).render(<App />)
