import { useState } from "react"
import type { Profile } from "./api"

export const diets: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Non-vegetarian",
}
export const demo = { diet: "veg", city: "Bengaluru", allergens: ["peanut"], budget: 300 }
export const allergenName = (name: string) => name.replaceAll("_", " ")

export type AccountMode = "Log in" | "Create account" | "Food preferences"
type Fields = Partial<Profile> & { password?: string }

export function Account({
  mode,
  profile,
  submit,
  change,
  logout,
  busy,
}: {
  mode: AccountMode
  profile?: Profile
  submit: (body: Fields) => void
  change: (next: AccountMode) => void
  logout: () => void
  busy: boolean
}) {
  const [weekly, setWeekly] = useState(!!profile?.weekly_budget)
  const signup = mode === "Create account"
  const editing = mode === "Food preferences"
  const initial = profile ?? { ...demo, allergens: [] as string[], budget: 500 }
  return (
    <form
      className="account"
      onSubmit={(e) => {
        e.preventDefault()
        const form = new FormData(e.currentTarget)
        const read = (name: string) => String(form.get(name) ?? "")
        const body: Fields = editing ? {} : { email: read("email").trim(), password: read("password") }
        if (signup || editing) {
          Object.assign(body, {
            city: read("city"),
            address: read("address").trim(),
            diet: read("diet"),
            allergens: form.getAll("allergen"),
            budget: Number(read("budget")),
          })
          if (editing) body.weekly_budget = weekly ? Number(read("weekly_budget")) : null
        }
        submit(body)
      }}
    >
      {editing ? (
        <p className="meta">{profile?.email || "Demo profile"}</p>
      ) : (
        <>
          <label>
            Email
            <input type="email" name="email" autoComplete="username" required />
          </label>
          <label>
            Password
            <input
              type="password"
              minLength={signup ? 8 : 1}
              placeholder={signup ? "At least 8 characters" : ""}
              name="password"
              autoComplete={signup ? "new-password" : "current-password"}
              required
            />
          </label>
        </>
      )}
      {(signup || editing) && (
        <>
          <div className="deck">
            <label>
              City
              <select name="city" defaultValue={initial.city}>
                {["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Diet
              <select name="diet" defaultValue={initial.diet}>
                {Object.entries(diets).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            Delivery address
            <input
              name="address"
              required={signup || !!profile?.email}
              maxLength={300}
              defaultValue={profile?.address}
              placeholder="House, street, neighbourhood"
            />
          </label>
          <fieldset>
            <legend>Allergens to avoid</legend>
            {["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"].map((a) => (
              <label key={a}>
                <input
                  name="allergen"
                  type="checkbox"
                  value={a}
                  defaultChecked={initial.allergens.includes(a)}
                />
                {allergenName(a)}
              </label>
            ))}
          </fieldset>
          <label>
            Budget per order (₹)
            <input name="budget" type="number" min="1" required defaultValue={initial.budget} />
          </label>
          {editing && (
            <>
              <label className="line">
                <input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} />
                Use weekly budget instead
              </label>
              {weekly && (
                <>
                  <label>
                    Weekly budget (₹)
                    <input
                      name="weekly_budget"
                      type="number"
                      min="7"
                      required
                      defaultValue={profile?.weekly_budget ?? initial.budget * 7}
                    />
                  </label>
                  <small>
                    Each day gets one seventh of the weekly budget. Extra spending reduces future
                    allowances. Changes to an existing target apply tomorrow.
                  </small>
                </>
              )}
            </>
          )}
        </>
      )}
      <button className="solid full" disabled={busy}>
        {editing ? "Save changes" : mode}
      </button>
      <button
        className="ghost full"
        type="button"
        disabled={busy}
        onClick={editing ? logout : () => change(signup ? "Log in" : "Create account")}
      >
        {editing ? "Log out" : signup ? "Log in" : "Create account"}
      </button>
    </form>
  )
}

export function Credits() {
  return (
    <>
      <p>This is a simulated ordering service. No payments or deliveries take place.</p>
      <p>
        Photos illustrate dishes. Dietary information comes from the supplied menu. Cross-contact
        information is unavailable.
      </p>
      <p>
        <a
          href="https://commons.wikimedia.org/wiki/File:Masala_Dosa_in_Banana_Leaf_with_Chutney.jpg"
          target="_blank"
          rel="noreferrer"
        >
          Masala Dosa in Banana Leaf with Chutney
        </a>{" "}
        by ideowl ·{" "}
        <a href="https://creativecommons.org/licenses/by/2.0/" target="_blank" rel="noreferrer">
          CC BY 2.0
        </a>
      </p>
      <p>
        <a
          href="https://commons.wikimedia.org/wiki/File:Famous_Mumbai_Pav_Bhaji.jpg"
          target="_blank"
          rel="noreferrer"
        >
          Famous Mumbai Pav Bhaji
        </a>{" "}
        by Jayesh2196 ·{" "}
        <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">
          CC BY-SA 4.0
        </a>
      </p>
      <p className="meta">
        Photos cropped to fit.{" "}
        <a href="/geist-OFL.txt" target="_blank" rel="noreferrer">
          Geist font license
        </a>
      </p>
    </>
  )
}
