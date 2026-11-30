const { request } = require('./faultline_backend.cjs');
exports.handler = async (event, context) => {
  if (event.requestContext.http.method !== 'GET' || event.rawPath !== '/products') {
    return { statusCode: 404, body: JSON.stringify({error: 'Route not found'}) };
  }
  const inventory = await request('inventory');
  if (inventory.status !== 200) {
    return { statusCode: 503, body: JSON.stringify({error: 'Inventory unavailable'}) };
  }
  return { statusCode: 200, body: inventory.body };
};
