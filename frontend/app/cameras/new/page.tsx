import Link from "next/link";

import AppHeader from "@/components/AppHeader";
import CameraForm from "@/components/CameraForm";

export default function NewCameraPage() {
  return (
    <>
      <AppHeader
        title="Home Camera Monitor"
        subtitle="Add Camera"
        actions={
          <Link className="button secondary" href="/dashboard">
            Back to Dashboard
          </Link>
        }
      />

      <main className="page">
        <div className="container narrow stack">
          <section className="page-intro">
            <p className="eyebrow">Setup</p>
            <h1 className="title">Add a New Home Camera</h1>
            <p className="subtitle">
              Enter stream details for your local camera. ONVIF fields are optional and only needed for PTZ.
            </p>
          </section>
          <CameraForm mode="create" />
        </div>
      </main>
    </>
  );
}
