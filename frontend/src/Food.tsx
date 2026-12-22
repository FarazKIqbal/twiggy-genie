import { useState } from "react"
import { Icon, Logo } from "./icons"
import { allergenName, diets } from "./Account"
import type { Cart, Dish, Item, Order, Profile } from "./api"

export const price = (n: number) => "₹" + n.toLocaleString("en-IN")
const photo = (name: string) =>
  /dosa/i.test(name) ? "/dosa.jpg" : /pav bhaji/i.test(name) ? "/pav.jpg" : null
export const dosa = "Add one Mysore Masala Dosa under ₹300"
const options = [
  ["Mysore Masala Dosa", dosa],
  ["Pav Bhaji", "Add one pav bhaji"],
]

function Picture({ name }: { name: string }) {
  const [error, setError] = useState(false)
  const url = photo(name)
  return url && !error ? (
    <img className="pic" src={url} alt="" onError={() => setError(true)} />
  ) : (
    <div className="placeholder">
      <Logo />
    </div>
  )
}

export function Welcome({
  send,
  busy,
  guest,
  budget,
}: {
  send: (message: string) => void
  busy: boolean
  guest: boolean
  budget: number
}) {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      hourCycle: "h23",
    }).format(new Date()),
  )
  const greeting = hour >= 17 ? "evening" : hour >= 12 ? "afternoon" : "morning"
  return (
    <>
      <div className="reply">
        <Logo />
        <p>
          Good {greeting}! What are you craving?{" "}
          {guest
            ? "Try a dish in the demo or tell me what you like."
            : "I’ll check the menu against your preferences."}
        </p>
      </div>
      <div className="deck ideas">
        {options.map(([name, prompt]) => (
          <button
            key={name}
            disabled={busy}
            onClick={() => send(budget !== 300 ? prompt.split(" under")[0] : prompt)}
          >
            <Picture name={name} />
            <span className="between">
              {name}
              <Icon name="arrow" />
            </span>
          </button>
        ))}
      </div>
      <div className="actions">
        <button className="chip" disabled={busy} onClick={() => send("Kuch spicy veg chahiye")}>
          <Icon name="chili" />
          Kuch spicy veg chahiye
        </button>
        <button className="chip" disabled={busy} onClick={() => send("What should I eat now?")}>
          <Icon name="clock" />
          Suggest a meal for now
        </button>
      </div>
    </>
  )
}

export function Card({
  dish,
  inCart,
  add,
  busy,
}: {
  dish: Dish
  inCart: boolean
  add?: () => void
  busy: boolean
}) {
  const d = dish
  return (
    <article className={"dish" + (photo(d.name) ? "" : " compact")}>
      {photo(d.name) && (
        <div className="art">
          <Picture name={d.name} />
        </div>
      )}
      <div className="desc">
        <div className="between">
          <span className="meta">{d.restaurant_name}</span>
          <span className="rating">
            <Icon name="star" />
            {d.rating}
          </span>
        </div>
        <h2>{d.name}</h2>
        <div className="tags">
          <span className={"veg " + (d.veg_type === "veg" ? "" : "spice")}>
            <i />
            {d.veg_type === "veg" ? "Veg" : d.veg_type === "egg" ? "Egg" : "Non-veg"}
          </span>
          {d.jain_friendly && <span className="tag">Jain</span>}
          {d.spice_level >= 3 && (
            <span className="tag spice">
              <Icon name="chili" />
              Spicy
            </span>
          )}
          <span className="tag">
            <Icon name="clock" />
            {d.eta} min
          </span>
        </div>
        <small>
          {d.allergens.length
            ? "Lists " + d.allergens.map(allergenName).join(", ")
            : "No allergens listed"}
        </small>
        <div className="between bottom">
          <strong className="money">{price(d.price)}</strong>
          {inCart ? (
            <span className="stamp">
              <Icon name="check" />
              In cart
            </span>
          ) : (
            add && (
              <button className="ghost" disabled={busy} onClick={add}>
                <Icon name="plus" />
                Add
              </button>
            )
          )}
        </div>
      </div>
    </article>
  )
}

export function CartPanel({
  cart,
  profile,
  edit,
  review,
  settings,
  busy,
}: {
  cart: Cart
  profile: Profile
  edit: (item: Item, n: number) => void
  review: () => void
  settings: () => void
  busy: boolean
}) {
  const n = cart.items.reduce((sum, item) => sum + item.quantity, 0)
  return (
    <div className="cart">
      <div className="cartHead between">
        <div className="line">
          <Icon name="bag" />
          <h2>Your cart</h2>
        </div>
        <small>
          {n} item{n === 1 ? "" : "s"}
        </small>
      </div>
      {!n && <p className="empty">Choose a dish or ask Genie to add one.</p>}
      {cart.items.map((i) => (
        <div key={i.id}>
          <div className="cartFood">
            <Picture name={i.name} />
            <div>
              <strong>{i.name}</strong>
              <small>{price(i.price)} each</small>
            </div>
            <strong className="price">{price(i.price * i.quantity)}</strong>
          </div>
          <div className="between edit">
            <div className="qty">
              <button
                disabled={busy}
                onClick={() => edit(i, i.quantity - 1)}
                aria-label={"Remove one " + i.name}
              >
                <Icon name="minus" />
              </button>
              {i.quantity}
              <button
                disabled={busy}
                onClick={() => edit(i, i.quantity + 1)}
                aria-label={"Add one " + i.name}
              >
                <Icon name="plus" />
              </button>
            </div>
            <button className="quiet" disabled={busy} onClick={() => edit(i, 0)}>
              Remove
            </button>
          </div>
        </div>
      ))}
      <div className="delivery">
        <div className="between">
          <span className="line">
            <Icon name="pin" />
            Deliver to
          </span>
          <button disabled={busy} onClick={settings}>
            {profile.address || profile.city}
          </button>
        </div>
        {!!n && (
          <div className="between">
            <span className="line">
              <Icon name="clock" />
              Delivery estimate
            </span>
            <strong>{cart.eta} min</strong>
          </div>
        )}
      </div>
      <div className="budget">
        <div className="between">
          <strong>{profile.weekly_budget ? "Available today" : "Order budget"}</strong>
          <span>{price(cart.budget)}</span>
        </div>
        <div className="meter">
          <i
            style={{
              width:
                (cart.budget ? Math.min(100, (100 * cart.total) / cart.budget) : cart.total ? 100 : 0) +
                "%",
              background: cart.over_by ? "var(--hot)" : undefined,
            }}
          />
        </div>
        {cart.over_by ? (
          <span className="over">{price(cart.over_by)} over budget</span>
        ) : (
          <span className="ok">{price(cart.remaining)} left in your budget</span>
        )}
      </div>
      <div className="between total">
        <span>Total</span>
        <strong className="money">{price(cart.total)}</strong>
      </div>
      <button className="solid full" disabled={busy || !n} onClick={review}>
        Review order <Icon name="arrow" />
      </button>
      <div className="line assurance">
        <Icon name="shield" />
        You’ll confirm before ordering
      </div>
    </div>
  )
}

export function Summary({ data }: { data: Cart | Order }) {
  return (
    <>
      <p>
        {data.restaurant_name} · {data.eta} min
      </p>
      {data.items.map((i) => (
        <div key={i.id} className="lineItem between">
          <span>
            {i.quantity} × {i.name}
          </span>
          <strong>{price(i.price * i.quantity)}</strong>
        </div>
      ))}
      <div className="between total">
        Total<strong className="money">{price(data.total)}</strong>
      </div>
    </>
  )
}
export function Preferences({ profile }: { profile: Pick<Profile, "diet" | "allergens"> }) {
  return (
    <div className="explain">
      <Icon name="shield" />
      {diets[profile.diet]} ·{" "}
      {profile.allergens.length
        ? "Avoiding " + profile.allergens.map(allergenName).join(", ")
        : "No allergies saved"}
    </div>
  )
}
