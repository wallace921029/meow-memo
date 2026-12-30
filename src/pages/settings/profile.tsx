import { useAuth } from "@/context/auth-context";
import { useIsMobile } from "@/hooks/use-mobile";
import { ProfileCard } from "@/components/settings/profile-card";
import { ProfileSettings } from "@/components/settings/profile-settings";
import { StorageOverviewCard } from "@/components/settings/user-level-badge";

export default function ProfilePage() {
  const { user } = useAuth();
  const isMobile = useIsMobile();
  if (!user) return null;
  return (
    <div className="space-y-5">
      {isMobile ? <ProfileSettings user={user} /> : <ProfileCard user={user} />}
      <StorageOverviewCard />
    </div>
  );
}
