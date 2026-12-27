import Link from "next/link";

import AppHeader from "@/components/AppHeader";
import CameraForm from "@/components/CameraForm";

type EditCameraPageProps = {
  params: Promise<{
    id: string;
  }>;
};

export default async function EditCameraPage({ params }: EditCameraPageProps) {
  const { id } = await params;
  const cameraId = Number(id);

  return (
    <>
      <AppHeader
        title="Home Camera Monitor"
        subtitle={`Edit Camera #${id}`}
        actions={
          <Link className="button secondary" href={`/cameras/${id}`}>
            Back to Camera
          </Link>
        }
      />

      <main className="page">
        <div className="container narrow stack">
          <section className="page-intro">
            <p className="eyebrow">Settings</p>
            <h1 className="title">Edit Camera Configuration</h1>
            <p className="subtitle">
              Update naming, stream connection, and optional ONVIF/PTZ fields for this device.
            </p>
          </section>

          {Number.isFinite(cameraId) ? (
            <CameraForm mode="edit" cameraId={cameraId} />
          ) : (
            <section className="panel">
              <p className="error-banner">Invalid camera id.</p>
            </section>
          )}
        </div>
      </main>
    </>
  );
}
