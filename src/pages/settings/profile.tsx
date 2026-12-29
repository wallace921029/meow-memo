import { useAuth } from "@/context/auth-context";
import { useIsMobile } from "@/hooks/use-mobile";
import { ProfileCard } from "@/components/settings/profile-card";
import { ProfileSettings } from "@/components/settings/profile-settings";

export default function ProfilePage() {
  const { user } = useAuth();
  const isMobile = useIsMobile();
  if (!user) return null;
  return isMobile ? <ProfileSettings user={user} /> : <ProfileCard user={user} />;
}
