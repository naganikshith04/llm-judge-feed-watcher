"use client";

import ChangesTable from "../../components/ChangesTable.tsx";

export default function ChangesPage() {
  return (
    <>
      <h1>History</h1>
      <p className="soft">
        Every change is kept, including the ones the judge called noise (shown dimmer). Filter freely: nothing is deleted.
        Corrections you make are stored separately from the judge&apos;s verdict and can be exported as eval rows.
      </p>
      <ChangesTable />
    </>
  );
}
