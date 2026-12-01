import { Suspense } from "react";
import { Spinner } from "@/components/ui";
import { ReviewView } from "./review-view";

export default function ReviewPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <ReviewView />
    </Suspense>
  );
}
