import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ErrorNote } from "../components/Bits";
import { errorMessage, fieldErrors } from "../lib/call";

export default function Login() {
  const { user, login, bootError } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});

  if (user) return <Navigate to={from} replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setFields({});
    try {
      await login({ email: email.trim(), password });
      nav(from, { replace: true });
    } catch (ex) {
      const f = fieldErrors(ex);
      if (Object.keys(f).length) setFields(f);
      else setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="auth-intro">
        <h1>Practise the first hours of a real case.</h1>
        <p>
          Work through an emergency department case one decision at a time. Each choice changes the patient, and the
          feedback points you back to the lecture page that explains it.
        </p>
      </div>
      <form className="auth-form" onSubmit={submit} noValidate>
        <h2>Log in</h2>
        {bootError && <ErrorNote>{bootError}</ErrorNote>}
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="field">
          <label className="field-label" htmlFor="email">Email</label>
          <input id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required aria-invalid={!!fields.email} />
          {fields.email && <p className="field-error">{fields.email}</p>}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="password">Password</label>
          <input id="password" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required aria-invalid={!!fields.password} />
          {fields.password && <p className="field-error">{fields.password}</p>}
        </div>
        <button className="btn btn-primary btn-block" type="submit" disabled={busy || !email || !password}>{busy ? "Logging in" : "Log in"}</button>
        <p className="auth-switch">New here? <Link to="/register">Create an account</Link></p>
      </form>
    </div>
  );
}
