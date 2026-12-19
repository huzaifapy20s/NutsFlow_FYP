import { Menu, LogOut, UserRound } from "lucide-react";
import { useDispatch, useSelector } from "react-redux";
import { logoutUser } from "../../features/auth/authSlice";

export default function Topbar({ onOpenMenu, mobileOpen }) {
  const dispatch = useDispatch();
  const { user } = useSelector(state => state.auth);
  return <div className="workspace-topbar">
    <div className="flex min-w-0 items-center gap-2"><button type="button" className="icon-button mobile-menu-button" aria-label="Open navigation" aria-expanded={mobileOpen} aria-controls="app-sidebar" onClick={onOpenMenu}><Menu size={20} /></button><span className="topbar-workspace">NutsFlow <span>/ Workspace</span></span></div>
    <div className="topbar-user"><span className="user-avatar" aria-hidden="true"><UserRound size={16} /></span><span className="user-name" title={user?.full_name}>{user?.full_name || "User"}<small>{user?.role || "-"}</small></span><button className="secondary-btn logout-button" onClick={() => dispatch(logoutUser())}><LogOut size={14} /><span>Logout</span></button></div>
  </div>;
}
