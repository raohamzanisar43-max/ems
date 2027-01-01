import {
  createContext,
  useCallback,
  useEffect,
  useState,
} from "react";

import api from "../api/client";
import { decodeJWT } from "../api/jwt";


export const AuthContext = createContext(null);


export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const stored =
      localStorage.getItem("user");

    return stored
      ? JSON.parse(stored)
      : null;
  });

  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);


  const login = useCallback(
    async (username, password) => {
      setLoading(true);
      setError("");

      try {
        const { data } =
          await api.post(
            "/api/auth/token/",
            {
              username,
              password,
            }
          );

        const claims =
          decodeJWT(data.access);

        const userInfo = {
          id: Number(
            claims.user_id
          ),

          username:
            claims.username,

          email:
            claims.email,

          role:
            claims.role,

          department_id:
            claims.department_id,

          custom_role_name:
            claims.custom_role_name ??
            null,

          can_see_all_departments:
            claims.can_see_all_departments,

          can_manage_employees:
            claims.can_manage_employees,

          can_manage_payroll:
            claims.can_manage_payroll,

          can_review_leaves_reports:
            claims.can_review_leaves_reports,

          can_manage_tasks_all:
            claims.can_manage_tasks_all,

          granted_permissions:
            claims.granted_permissions,

          profile_picture_url:
            null,
        };

        localStorage.setItem(
          "access_token",
          data.access
        );

        localStorage.setItem(
          "refresh_token",
          data.refresh
        );

        localStorage.setItem(
          "user",
          JSON.stringify(userInfo)
        );

        setUser(userInfo);

        return true;

      } catch (err) {
        const msg =
          err.response?.data?.detail ||
          "Couldn't sign in — check the username and password.";

        setError(msg);

        return false;

      } finally {
        setLoading(false);
      }
    },
    []
  );


  const logout = useCallback(() => {
    localStorage.removeItem(
      "access_token"
    );

    localStorage.removeItem(
      "refresh_token"
    );

    localStorage.removeItem(
      "user"
    );

    setUser(null);
  }, []);


  /*
   * Load the complete profile after authentication.
   *
   * This gives the shell access to the employee's profile picture
   * without changing the JWT structure.
   */
  useEffect(() => {
    if (!user) return;

    let cancelled = false;

    api
      .get("/api/auth/my-profile/")
      .then(({ data }) => {
        if (cancelled) return;

        const mergedUser = {
          ...user,
          ...(data.user || {}),
          id: user.id,
          department_id: data.user?.department ?? null,
        };

        localStorage.setItem(
          "user",
          JSON.stringify(mergedUser)
        );

        setUser(mergedUser);
      })
      .catch(() => {
        // Do not log the user out if the profile request fails.
      });

    return () => {
      cancelled = true;
    };
  }, [user?.id]);


  const canSeeAllDepartments =
    user?.can_see_all_departments ??
    [
      "ADMIN",
      "CEO",
      "HR",
      "COO",
      "OPERATION_MANAGER",
    ].includes(user?.role);


  const isTeamLead =
    user?.role === "TEAM_LEAD";

  const isFinance =
    user?.role === "FINANCE";

  const isHR =
    user?.role === "HR";

  const isCEO =
    user?.role === "CEO";

  const isCTO =
    user?.role === "CTO";

  const isBusinessHead =
    user?.role === "BUSINESS_HEAD";

  // Manages specific departments only: a team lead their own, the CTO
  // Development, a business head Sales and Marketing.
  const isDepartmentManager =
    isTeamLead || isCTO || isBusinessHead;

  // Given by HR/Admin, personally or through a custom role.
  const hasGrant = (permission) =>
    (user?.granted_permissions || []).includes(permission);

  const canSeeAllEmployees =
    canSeeAllDepartments ||
    hasGrant("can_manage_employees");

  const canSeeOtherEmployees =
    canSeeAllEmployees ||
    isDepartmentManager;

  // The COO has the same full access as an admin.
  const isAdmin =
    ["ADMIN", "COO"].includes(user?.role);


  // They see every department and manage everyone's tasks; the rest is view-only.
  const isOperationManager =
    user?.role === "OPERATION_MANAGER";

  const canManageAllDepartments =
    isAdmin || isHR || isCEO;

  const canEditAllEmployees =
    canManageAllDepartments ||
    hasGrant("can_manage_employees");


  const canManageEmployees =
    user?.can_manage_employees ??
    (
      canManageAllDepartments ||
      isDepartmentManager
    );


  const canManagePayroll =
    user?.can_manage_payroll ??
    (
      isFinance ||
      isHR ||
      isAdmin
    );


  const canReviewLeavesReports =
    user?.can_review_leaves_reports ??
    (
      canManageAllDepartments ||
      isDepartmentManager
    );


  const canManageTasksAll =
    user?.can_manage_tasks_all ??
    (
      isOperationManager ||
      canManageAllDepartments ||
      isDepartmentManager
    );


  return (
    <AuthContext.Provider
      value={{
        user,

        login,
        logout,

        error,
        loading,

        canSeeAllDepartments,
        canSeeAllEmployees,
        canManageAllDepartments,
        canEditAllEmployees,

        isTeamLead,
        isDepartmentManager,
        isBusinessHead,
        canSeeOtherEmployees,
        isFinance,
        isHR,
        isCEO,
        isCTO,
        isOperationManager,
        isAdmin,

        canManageEmployees,
        canManagePayroll,
        canReviewLeavesReports,
        canManageTasksAll,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}