import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/endpoints";
import type { NotificationItem, Page } from "../api/types";
import { useAuth } from "../auth/useAuth";
import { Button, EmptyState, ErrorNotice, ErrorState, Loading, PageHead } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { allowedNotificationLink, notificationKeys } from "../lib/notifications";

type Filter = "ALL" | "UNREAD" | "READ";

const filters: { value: Filter; label: string }[] = [
  { value: "ALL", label: "All" },
  { value: "UNREAD", label: "Unread" },
  { value: "READ", label: "Read" },
];

export function NotificationsPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<Filter>("ALL");
  const key = notificationKeys.list(user?.id);
  const query = useQuery({ queryKey: key, queryFn: () => api.notifications(), enabled: !!user });
  const mutation = useMutation({
    mutationFn: ({ id, read }: { id: string; read: boolean }) => api.setNotificationRead(id, read),
    onMutate: async ({ id, read }) => {
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<Page<NotificationItem>>(key);
      queryClient.setQueryData<Page<NotificationItem>>(key, (current) => current && {
        ...current,
        items: current.items.map((item) => item.id === id ? { ...item, read } : item),
      });
      return { previous };
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) queryClient.setQueryData(key, context.previous);
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: key });
    },
  });
  const items = query.data?.items ?? [];
  const visible = items.filter((item) => filter === "ALL" || (filter === "UNREAD" ? !item.read : item.read));
  const unread = items.filter((item) => !item.read).length;

  return <><PageHead title="Notifications" description="Updates from your workspace. Delivery is in-app only." />
    <div className="tabs" role="group" aria-label="Filter notifications">{filters.map(({ value, label }) => <button key={value} type="button" className={filter === value ? "active" : ""} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}{value === "UNREAD" && unread > 0 ? ` (${unread})` : ""}</button>)}</div>
    {mutation.error ? <><ErrorNotice error={mutation.error} fallback="The read state could not be saved." />{mutation.variables && <Button className="small" onClick={() => mutation.mutate(mutation.variables)}>Retry read state change</Button>}</> : null}
    {query.isLoading ? <Loading label="Loading notifications" />
      : query.error ? <ErrorState error={query.error} retry={() => void query.refetch()} />
        : visible.length ? <ul className="notification-list">{visible.map((item) => {
          const href = allowedNotificationLink(item.link, user?.role);
          return <li key={item.id} className={`notification-item${item.read ? "" : " unread"}`}>
            <div className="notification-main">
              <div className="notification-heading"><h2>{item.title}</h2><span className={item.read ? "badge" : "badge pending"}>{item.read ? "Read" : "Unread"}</span></div>
              <p>{item.body}</p>
              <div className="row-meta">{formatDateTime(item.created_at)}{item.event_type ? ` · ${item.event_type.replaceAll("_", " ")}` : ""}</div>
              {href && <Link to={href}>Open subject</Link>}
            </div>
            <Button className="small" aria-label={`Mark notification ${item.read ? "unread" : "read"}`} disabled={mutation.isPending && mutation.variables?.id === item.id} onClick={() => mutation.mutate({ id: item.id, read: !item.read })}>{item.read ? "Mark unread" : "Mark read"}</Button>
          </li>;
        })}</ul>
          : <EmptyState title={filter === "ALL" ? "No notifications" : filter === "UNREAD" ? "No unread notifications" : "No read notifications"}>Updates that need your attention will appear here.</EmptyState>}
  </>;
}
