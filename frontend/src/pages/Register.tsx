import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { ErrorNote } from "../components/Bits";
import { PasswordInput } from "../components/PasswordInput";
import { errorMessage, fieldErrors, isStatus } from "../lib/call";

export default function Register() {
  const { user, register } = useAuth();
  const nav = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [gender, setGender] = useState<"male" | "female" | "">("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});

  if (user) return <Navigate to="/" replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!gender) return;
    setBusy(true);
    setErr(null);
    setFields({});
    try {
      await register({ name: name.trim(), email: email.trim(), password, doctor_gender: gender });
      nav("/", { replace: true });
    } catch (ex) {
      if (isStatus(ex, 409)) setFields({ email: errorMessage(ex) });
      else {
        const f = fieldErrors(ex);
        if (Object.keys(f).length) setFields(f);
        else setErr(errorMessage(ex));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Create your account."
      intro="Your placement result, cases and scores are saved to your account, so you can stop and continue later."
    >
      <form className="auth-form" onSubmit={submit} noValidate>
        <h2 className="sr-only">Register</h2>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="field">
          <label className="field-label" htmlFor="name">Full name</label>
          <input id="name" className="input" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required aria-invalid={!!fields.name} />
          {fields.name && <p className="field-error">{fields.name}</p>}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="email">Email</label>
          <input id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required aria-invalid={!!fields.email} />
          {fields.email && <p className="field-error">{fields.email}</p>}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="password">Password</label>
          <PasswordInput id="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} aria-invalid={!!fields.password} aria-describedby="pw-hint" />
          <p id="pw-hint" className="field-hint">At least 8 characters.</p>
          {fields.password && <p className="field-error">{fields.password}</p>}
        </div>
        <fieldset className="field radios">
          <legend className="field-label">Doctor's gender</legend>
          <label className="radio"><input type="radio" name="gender" checked={gender === "female"} onChange={() => setGender("female")} /> Female</label>
          <label className="radio"><input type="radio" name="gender" checked={gender === "male"} onChange={() => setGender("male")} /> Male</label>
          {fields.doctor_gender && <p className="field-error">{fields.doctor_gender}</p>}
        </fieldset>
        <button className="btn btn-primary btn-block" type="submit" disabled={busy || !name || !email || password.length < 8 || !gender}>{busy ? "Creating account" : "Create account"}</button>
        <p className="auth-switch">Already registered? <Link to="/login">Log in</Link></p>
      </form>
    </AuthLayout>
  );
}
