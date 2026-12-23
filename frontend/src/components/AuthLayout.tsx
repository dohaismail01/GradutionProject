import type { ReactNode } from "react";
import { ApexScene } from "./ApexScene";
import { Logo } from "./Logo";

/** Shared by log in and register: the form on one side, the meaning of the name on the other. */
export function AuthLayout({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-side">
        <Logo />
        <div className="auth-body">
          <header className="auth-intro">
            <h1>{title}</h1>
            <p>{intro}</p>
          </header>
          {children}
        </div>
      </div>
      <ApexScene />
    </div>
  );
}
