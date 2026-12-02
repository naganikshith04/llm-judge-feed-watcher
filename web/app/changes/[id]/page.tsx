"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import Marginalia from "../../../components/Marginalia.tsx";
import { Empty, ErrorState } from "../../../components/States.tsx";

export default function ChangeDetailPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  if (!Number.isInteger(id) || id < 1) {
    return (
      <ErrorState title="That is not a change id" message="Open a change from the history table." />
    );
  }
  return (
    <>
      <p><Link href="/changes">Back to history</Link></p>
      <Marginalia id={id} />
      <Empty title="That is the full audit trail.">Label, confidence, model, prompt version and raw output are stored for every judged change.</Empty>
    </>
  );
}
