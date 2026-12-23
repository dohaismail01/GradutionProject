import { useState, type ComponentPropsWithRef } from "react";

/** A password box with a Show / Hide button. */
export function PasswordInput(props: Omit<ComponentPropsWithRef<"input">, "type" | "className">) {
  const [shown, setShown] = useState(false);
  return (
    <div className="password">
      <input {...props} className="input" type={shown ? "text" : "password"} />
      <button type="button" aria-label={shown ? "Hide password" : "Show password"} onClick={() => setShown(!shown)}>
        {shown ? "Hide" : "Show"}
      </button>
    </div>
  );
}
