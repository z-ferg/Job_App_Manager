import { request } from './client.js';

export async function getWeeklySummary(student_id) {
    return request(`/weekly-summary?student_id=${student_id}`);
}
