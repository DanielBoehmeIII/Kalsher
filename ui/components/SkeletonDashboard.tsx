"use client";

import { Skeleton } from "./ui-elements";

export function SkeletonDashboard() {
  return (
    <div className="grid gap-4">
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 8 }).map((_, index) => (
          <Skeleton key={index} className="h-40" />
        ))}
      </section>
      <Skeleton className="h-72" />
      <Skeleton className="h-96" />
    </div>
  );
}
