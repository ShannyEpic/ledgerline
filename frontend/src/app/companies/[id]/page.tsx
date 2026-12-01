import { Suspense } from "react";
import { Spinner } from "@/components/ui";
import { CompanyView } from "./company-view";

export default function CompanyPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <CompanyView />
    </Suspense>
  );
}
