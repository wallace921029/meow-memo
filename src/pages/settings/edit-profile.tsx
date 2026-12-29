import { useLocation, useNavigate } from "react-router";
import { ProfileSettings } from "@/components/settings/profile-settings";
import { useAuth } from "@/context/auth-context";

export default function EditProfilePage() {
  const { user } = useAuth();
  const { state } = useLocation();
  const navigate = useNavigate();

  function returnToProfile() {
    if (state?.from === "/settings/profile") void navigate(-1);
    else void navigate("/settings/profile", { replace: true });
  }

  return user && <ProfileSettings user={user} onFinish={returnToProfile} />;
}
