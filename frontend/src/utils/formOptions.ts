type CategoryOption = { id: string; name: string; icon?: string };

/**
 * Categories to offer when editing `item`, including the one it already has.
 *
 * That category may be missing from the list, for example because it was
 * deleted. Without it the select would fall back to "none" and saving any other
 * change would silently clear the category.
 */
export function withCurrentCategory(
  categories: CategoryOption[],
  item?: { category_id?: string | null; category_name?: string | null; category_icon?: string | null } | null,
): CategoryOption[] {
  if (!item?.category_id || categories.some((c) => c.id === item.category_id)) return categories;
  return [...categories, { id: item.category_id, name: item.category_name || 'Current category', icon: item.category_icon || undefined }];
}

/** Accounts to offer when editing, including one that was since archived or deleted. */
export function withCurrentAccount(
  accounts: { id: string; name: string }[],
  id?: string | null,
  name?: string | null,
): { id: string; name: string }[] {
  if (!id || accounts.some((a) => a.id === id)) return accounts;
  return [...accounts, { id, name: name || 'Current account' }];
}
