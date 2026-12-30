import SwiftUI

extension Decimal {
    func money(_ currency: String) -> String {
        formatted(.currency(code: currency).presentation(.narrow))
    }

    var double: Double { NSDecimalNumber(decimal: self).doubleValue }

    /// How a text field should start out: no grouping, the user's decimal separator.
    var fieldText: String {
        formatted(.number.grouping(.never).precision(.fractionLength(0...2)))
    }

    /// Reads what the user typed, or nil when it isn't a number.
    static func typed(_ text: String) -> Decimal? {
        let style = Decimal.FormatStyle(locale: .current)
        let clean = text.trimmingCharacters(in: .whitespaces)
        guard !clean.isEmpty, var value = try? Decimal(clean, format: style, lenient: false) else { return nil }
        var rounded = Decimal()
        NSDecimalRound(&rounded, &value, 2, .plain)
        return rounded
    }
}

/// The server's calendar dates, as YYYY-MM-DD in the user's own time zone.
enum Day {
    private static let formatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    static func date(_ text: String) -> Date { formatter.date(from: String(text.prefix(10))) ?? .now }
    static func text(_ date: Date) -> String { formatter.string(from: date) }

    static func label(_ text: String) -> String {
        let day = date(text)
        if Calendar.current.isDateInToday(day) { return "Today" }
        if Calendar.current.isDateInYesterday(day) { return "Yesterday" }
        if Calendar.current.isDateInTomorrow(day) { return "Tomorrow" }
        return day.formatted(date: .abbreviated, time: .omitted)
    }

    static func daysUntil(_ text: String) -> Int {
        let calendar = Calendar.current
        return calendar.dateComponents([.day], from: calendar.startOfDay(for: .now), to: date(text)).day ?? 0
    }
}

struct AmountField: View {
    let title: String
    @Binding var text: String
    var allowsNegative = false

    var body: some View {
        LabeledContent(title) {
            TextField("0", text: $text)
                .keyboardType(allowsNegative ? .numbersAndPunctuation : .decimalPad)
                .multilineTextAlignment(.trailing)
        }
    }
}

/// A sheet's form with Cancel and Save, which stays open and shows why when saving fails.
struct EditSheet<Content: View>: View {
    let title: String
    var saveLabel = "Save"
    let canSave: Bool
    let save: () async throws -> Void
    @ViewBuilder let content: Content

    @Environment(\.dismiss) private var dismiss
    @State private var isSaving = false
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form { content }
                .scrollDismissesKeyboard(.interactively)
                .navigationTitle(title)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                    ToolbarItem(placement: .confirmationAction) {
                        if isSaving { ProgressView() } else {
                            Button(saveLabel) { run() }.disabled(!canSave)
                        }
                    }
                }
                .problemAlert($problem)
        }
        .interactiveDismissDisabled(isSaving)
    }

    private func run() {
        isSaving = true
        Task {
            do {
                try await save()
                dismiss()
            } catch {
                problem = error.localizedDescription
            }
            isSaving = false
        }
    }
}

extension View {
    func problemAlert(_ problem: Binding<String?>) -> some View {
        alert("That didn't work", isPresented: Binding(get: { problem.wrappedValue != nil }, set: { if !$0 { problem.wrappedValue = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(problem.wrappedValue ?? "")
        }
    }
}

/// Shows a spinner, an error with a retry, or the loaded content.
struct Loaded<Value, Content: View>: View {
    let value: Value?
    let problem: String?
    let retry: () async -> Void
    @ViewBuilder let content: (Value) -> Content

    var body: some View {
        if let value {
            content(value)
        } else if let problem {
            ContentUnavailableView {
                Label("Couldn't load", systemImage: "wifi.exclamationmark")
            } description: {
                Text(problem)
            } actions: {
                Button("Try again") { Task { await retry() } }.buttonStyle(.borderedProminent)
            }
        } else {
            ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }
}
