import LoginForm from "@/components/LoginForm";

export default function LoginPage() {
  return (
    <main className="auth-page">
      <div className="auth-shell">
        <section className="panel soft auth-card">
          <div className="auth-header">
            <p className="eyebrow">Private Home Deployment</p>
            <h1 className="auth-title">Home Camera Monitor</h1>
            <p className="subtitle">
              Securely monitor your cameras from desktop and phone in one unified dashboard.
            </p>
          </div>

          <LoginForm />

          <div className="auth-helper">
            <p className="note">Use the default local account configured in your `.env` files.</p>
            <p className="note">Keep cameras on your trusted home network whenever possible.</p>
          </div>
        </section>
      </div>
    </main>
  );
}
