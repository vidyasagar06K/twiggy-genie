import { useEffect, useState } from 'react'

import {
  ArrowRight,
  ChefHat,
  CircleAlert,
  Leaf,
  LogOut,
  MapPin,
  ShieldCheck,
  Wallet,
} from 'lucide-react'

import {
  authApi,
  extractToken,
  profileApi,
} from './api'


const CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi',
  'Hyderabad',
  'Chennai',
  'Pune',
]


const DIETS = [
  { value: 'veg', label: 'Vegetarian' },
  { value: 'jain', label: 'Jain' },
  { value: 'eggetarian', label: 'Eggetarian' },
  { value: 'nonveg', label: 'Non-vegetarian' },
]


const ALLERGENS = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'egg', label: 'Egg' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'soy', label: 'Soy' },
  { value: 'tree_nut', label: 'Tree nuts' },
]


const TOKEN_KEY = 'twiggy_genie_token'
const MODE_KEY = 'twiggy_genie_mode'


const DEFAULT_PROFILE = {
  diet: 'veg',
  city: 'Bengaluru',
  allergens: [],
  budget: '1000',
  address: '',
}


function getDietLabel(value) {
  return DIETS.find(
    (diet) => diet.value === value
  )?.label || value
}


function formatCurrency(amount) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount)
}


function buildPreferences(form) {
  if (
    String(form.budget).trim() === '' ||
    !Number.isInteger(Number(form.budget)) ||
    Number(form.budget) < 0 ||
    Number(form.budget) > 1000000
  ) {
    throw new Error('Enter a valid budget between ₹0 and ₹10,00,000.')
  }

  return {
    diet: form.diet,
    city: form.city,
    allergens: form.allergens,
    budget: Number(form.budget),
  }
}


function ErrorNotice({ message }) {
  if (!message) {
    return null
  }

  return (
    <div className="error-notice" role="alert">
      <CircleAlert size={19} />
      <span>{message}</span>
    </div>
  )
}


function Brand() {
  return (
    <div className="brand">
      <div className="brand-icon">
        <ChefHat size={26} />
      </div>

      <div>
        <strong>Twiggy Genie</strong>
        <span>AI food ordering assistant</span>
      </div>
    </div>
  )
}


function PreferenceFields({
  form,
  setForm,
  showAddress = false,
}) {
  function updateField(field, value) {
    setForm((previous) => ({
      ...previous,
      [field]: value,
    }))
  }

  function toggleAllergen(value) {
    setForm((previous) => ({
      ...previous,

      allergens: previous.allergens.includes(value)
        ? previous.allergens.filter(
            (item) => item !== value
          )
        : [...previous.allergens, value],
    }))
  }

  return (
    <>
      <div className="field-grid">

        <label className="field">
          <span>Food preference</span>

          <select
            value={form.diet}
            onChange={(event) => updateField(
              'diet',
              event.target.value
            )}
          >
            {DIETS.map((diet) => (
              <option
                key={diet.value}
                value={diet.value}
              >
                {diet.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Delivery city</span>

          <select
            value={form.city}
            onChange={(event) => updateField(
              'city',
              event.target.value
            )}
          >
            {CITIES.map((city) => (
              <option key={city} value={city}>
                {city}
              </option>
            ))}
          </select>
        </label>

      </div>

      <label className="field">
        <span>Order budget (₹)</span>

        <input
          type="number"
          min="0"
          max="1000000"
          step="1"
          required
          value={form.budget}
          onChange={(event) => updateField(
            'budget',
            event.target.value
          )}
        />
      </label>

      {showAddress && (
        <label className="field">
          <span>Delivery address</span>

          <textarea
            rows={3}
            minLength={5}
            maxLength={500}
            required
            placeholder="Enter a synthetic delivery address for testing"
            value={form.address}
            onChange={(event) => updateField(
              'address',
              event.target.value
            )}
          />
        </label>
      )}

      <fieldset className="allergen-fieldset">
        <legend>Allergens to avoid</legend>

        <div className="allergen-list">
          {ALLERGENS.map((allergen) => (
            <label
              key={allergen.value}
              className={`allergen-chip ${
                form.allergens.includes(allergen.value)
                  ? 'selected'
                  : ''
              }`}
            >
              <input
                type="checkbox"
                checked={form.allergens.includes(
                  allergen.value
                )}
                onChange={() => toggleAllergen(
                  allergen.value
                )}
              />

              {allergen.label}
            </label>
          ))}
        </div>
      </fieldset>
    </>
  )
}


function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState('login')

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const [form, setForm] = useState({
    ...DEFAULT_PROFILE,
    allergens: [],
  })

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')


  function changeMode(nextMode) {
    setMode(nextMode)
    setPassword('')
    setError('')
  }


  async function handleSubmit(event) {
    event.preventDefault()

    if (loading) {
      return
    }

    setLoading(true)
    setError('')

    try {
      let response

      if (mode === 'login') {

        response = await authApi.login({
          email: email.trim(),
          password,
        })

      } else if (mode === 'signup') {

        response = await authApi.signup({
          email: email.trim(),
          password,
          address: form.address.trim(),
          ...buildPreferences(form),
        })

      } else {

        response = await authApi.createDemo(
          buildPreferences(form)
        )

      }

      const token = extractToken(response)

      const profile = await profileApi.get(token)

      onAuthenticated(
        token,
        profile,
        mode === 'demo' ? 'demo' : 'account'
      )

    } catch (requestError) {

      setError(requestError.message)

    } finally {

      setLoading(false)

    }
  }


  const heading = {
    login: 'Welcome back',
    signup: 'Create your account',
    demo: 'Try Twiggy Genie',
  }[mode]


  return (
    <main className="auth-layout">

      <section className="auth-intro">

        <Brand />

        <div className="intro-content">
          <h1>Your food.<br />Your preferences.</h1>

          <p>
            Discover meals that match your taste,
            budget and dietary preferences.
          </p>

          <div className="intro-benefits">

            <div>
              <Leaf size={22} />

              <span>
                Food discovery with dietary preferences
              </span>
            </div>

            <div>
              <Wallet size={22} />

              <span>
                Budget-conscious ordering
              </span>
            </div>

            <div>
              <ShieldCheck size={22} />

              <span>
                Order placement only after confirmation
              </span>
            </div>

          </div>
        </div>

        <p className="demo-notice">
          Challenge prototype using simulated restaurants
          and synthetic orders. No real food is delivered.
        </p>

      </section>

      <section className="auth-panel">

        <div className="auth-card">

          <h2>{heading}</h2>

          <p className="muted">
            {mode === 'demo'
              ? 'Start a fresh evaluation session without a password.'
              : 'Sign in or create an account to manage your preferences.'}
          </p>

          <div className="auth-tabs">

            {[
              ['login', 'Sign in'],
              ['signup', 'Sign up'],
              ['demo', 'Try demo'],
            ].map(([value, label]) => (

              <button
                key={value}
                type="button"
                disabled={loading}
                aria-pressed={mode === value}
                className={
                  mode === value ? 'active' : ''
                }
                onClick={() => changeMode(value)}
              >
                {label}
              </button>

            ))}

          </div>

          <ErrorNotice message={error} />

          <form
            className="form-stack"
            onSubmit={handleSubmit}
          >

            {mode !== 'demo' && (
              <>
                <label className="field">

                  <span>Email address</span>

                  <input
                    type="email"
                    autoComplete="email"
                    required
                    placeholder="you@example.com"
                    value={email}
                    onChange={(event) => setEmail(
                      event.target.value
                    )}
                  />

                </label>

                <label className="field">

                  <span>Password</span>

                  <input
                    type="password"
                    required
                    minLength={
                      mode === 'signup' ? 12 : 1
                    }
                    maxLength={128}
                    autoComplete={
                      mode === 'signup'
                        ? 'new-password'
                        : 'current-password'
                    }
                    value={password}
                    onChange={(event) => setPassword(
                      event.target.value
                    )}
                  />

                  {mode === 'signup' && (
                    <small>
                      Minimum 12 characters.
                    </small>
                  )}

                </label>
              </>
            )}

            {mode !== 'login' && (
              <PreferenceFields
                form={form}
                setForm={setForm}
                showAddress={mode === 'signup'}
              />
            )}

            <button
              type="submit"
              className="primary-button"
              disabled={loading}
            >
              {loading
                ? 'Please wait...'
                : {
                    login: 'Sign in',
                    signup: 'Create account',
                    demo: 'Start demo',
                  }[mode]}

              {!loading && <ArrowRight size={19} />}
            </button>

          </form>

        </div>

      </section>

    </main>
  )
}


function ProfileScreen({
  token,
  profile,
  mode,
  onUpdated,
  onLogout,
}) {
  const [form, setForm] = useState({
    diet: profile.diet,
    city: profile.city,
    allergens: [...profile.allergens],
    budget: String(profile.budget),
    address: profile.address,
  })

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')


  async function handleSave(event) {
    event.preventDefault()

    if (saving) {
      return
    }

    setSaving(true)
    setError('')
    setSuccess('')

    try {
      const payload = {
        ...buildPreferences(form),
        address: form.address.trim(),

        expected_version: profile.profile_version,
      }

      const updated = await profileApi.update(
        token,
        payload
      )

      setForm({
        diet: updated.diet,
        city: updated.city,
        allergens: [...updated.allergens],
        budget: String(updated.budget),
        address: updated.address,
      })

      onUpdated(updated)

      setSuccess('Your preferences have been updated.')

    } catch (requestError) {

      setError(requestError.message)

    } finally {

      setSaving(false)

    }
  }


  async function reloadProfile() {
    setSaving(true)
    setError('')
    setSuccess('')

    try {
      const updated = await profileApi.get(token)

      setForm({
        diet: updated.diet,
        city: updated.city,
        allergens: [...updated.allergens],
        budget: String(updated.budget),
        address: updated.address,
      })

      onUpdated(updated)

    } catch (requestError) {

      setError(requestError.message)

    } finally {

      setSaving(false)

    }
  }


  return (
    <main className="workspace">

      <header className="workspace-header">

        <Brand />

        <div className="header-actions">

          {mode === 'demo' && (
            <span className="demo-label">
              Demo session
            </span>
          )}

          <button
            type="button"
            className="secondary-button"
            disabled={saving}
            onClick={onLogout}
          >
            <LogOut size={18} />
            Sign out
          </button>

        </div>

      </header>

      <section className="profile-layout">

        <div className="profile-summary">

          <h1>Your profile</h1>

          <p className="muted">
            Manage the preferences Genie uses to
            personalize food discovery and ordering.
          </p>

          <div className="summary-card">

            <span className="muted">
              Food preference
            </span>

            <div>
              <Leaf size={21} />
              <strong>
                {getDietLabel(profile.diet)}
              </strong>
            </div>

          </div>

          <div className="summary-card">

            <span className="muted">
              Delivery city
            </span>

            <div>
              <MapPin size={21} />
              <strong>{profile.city}</strong>
            </div>

          </div>

          <div className="summary-card">

            <span className="muted">
              Order budget
            </span>

            <div>
              <Wallet size={21} />
              <strong>
                {formatCurrency(profile.budget)}
              </strong>
            </div>

          </div>

          <div className="summary-card">

            <span className="muted">
              Allergens to avoid
            </span>

            <strong>
              {profile.allergens.length
                ? profile.allergens.join(', ')
                : 'None selected'}
            </strong>

          </div>

          <p className="muted account-email">
            Signed in as {profile.email}
          </p>

        </div>

        <section className="profile-editor">

          <div className="section-heading">

            <h2>Edit preferences</h2>

            <button
              type="button"
              className="secondary-button"
              disabled={saving}
              onClick={reloadProfile}
            >
              Refresh
            </button>

          </div>

          <ErrorNotice message={error} />

          {success && (
            <div
              className="success-notice"
              role="status"
            >
              <ShieldCheck size={19} />
              {success}
            </div>
          )}

          <form
            className="form-stack"
            onSubmit={handleSave}
          >

            <PreferenceFields
              form={form}
              setForm={setForm}
              showAddress
            />

            <button
              type="submit"
              className="primary-button"
              disabled={saving}
            >
              {saving
                ? 'Saving...'
                : 'Save preferences'
              }
            </button>

          </form>

          <p className="muted profile-version">
            Profile version: {profile.profile_version}
          </p>

        </section>

      </section>

    </main>
  )
}


export default function App() {
  const [token, setToken] = useState(
    () => sessionStorage.getItem(TOKEN_KEY)
  )

  const [mode, setMode] = useState(
    () => sessionStorage.getItem(MODE_KEY) || 'account'
  )

  const [profile, setProfile] = useState(null)

  const [restoring, setRestoring] = useState(
    () => Boolean(sessionStorage.getItem(TOKEN_KEY))
  )


  useEffect(() => {
    const savedToken = sessionStorage.getItem(TOKEN_KEY)

    if (!savedToken) {
      return
    }

    const controller = new AbortController()

    profileApi.get(savedToken, controller.signal)

      .then((savedProfile) => {

        if (!controller.signal.aborted) {
          setProfile(savedProfile)
        }

      })

      .catch(() => {

        if (!controller.signal.aborted) {

          sessionStorage.removeItem(TOKEN_KEY)
          sessionStorage.removeItem(MODE_KEY)

          setToken(null)
          setProfile(null)

        }

      })

      .finally(() => {

        if (!controller.signal.aborted) {
          setRestoring(false)
        }

      })

    return () => controller.abort()

  }, [])


  function handleAuthenticated(
    newToken,
    newProfile,
    newMode
  ) {
    sessionStorage.setItem(TOKEN_KEY, newToken)
    sessionStorage.setItem(MODE_KEY, newMode)

    setToken(newToken)
    setProfile(newProfile)
    setMode(newMode)
  }


  function handleLogout() {
    sessionStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(MODE_KEY)

    setToken(null)
    setProfile(null)
    setMode('account')
  }


  if (restoring) {
    return (
      <main className="loading-screen">
        <Brand />
        <p>Restoring your session...</p>
      </main>
    )
  }


  if (!token || !profile) {

    return (
      <AuthScreen
        onAuthenticated={handleAuthenticated}
      />
    )

  }


  return (
    <ProfileScreen
      key={profile.user_id}
      token={token}
      profile={profile}
      mode={mode}
      onUpdated={setProfile}
      onLogout={handleLogout}
    />
  )
}